import aws_cdk as cdk
from aws_cdk import aws_lambda as lambda_
from aws_cdk.assertions import Match, Template
from stack import TOKEN_PARAMETER, FreeGamesStack, GithubDeployStack


def make_template() -> Template:
    app = cdk.App()
    stack = FreeGamesStack(
        app,
        "Test",
        code=lambda_.Code.from_inline("def lambda_handler(e, c): pass"),
    )
    return Template.from_stack(stack)


def test_table_is_provisioned_1_1_with_pk_sk():
    make_template().has_resource_properties(
        "AWS::DynamoDB::Table",
        {
            "BillingMode": Match.absent(),  # absent = provisioned
            "ProvisionedThroughput": {"ReadCapacityUnits": 1, "WriteCapacityUnits": 1},
            "KeySchema": [
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
        },
    )


def test_lambda_config():
    make_template().has_resource_properties(
        "AWS::Lambda::Function",
        {
            "Runtime": "python3.13",
            "Handler": "handler.lambda_handler",
            "Timeout": 60,
            "Environment": {
                "Variables": Match.object_like(
                    {
                        "STORAGE_BACKEND": "dynamodb",
                        "DYNAMODB_CREATE_TABLE": "false",
                        "TELEGRAM_BOT_API_KEY_PARAM": TOKEN_PARAMETER,
                    }
                )
            },
        },
    )
    template = make_template()
    template.resource_count_is("AWS::Lambda::Function", 1)
    # No VPC (a NAT gateway would cost ~$32/month).
    template.has_resource_properties(
        "AWS::Lambda::Function", {"VpcConfig": Match.absent()}
    )


def test_runs_every_6_hours():
    make_template().has_resource_properties(
        "AWS::Events::Rule", {"ScheduleExpression": "rate(6 hours)"}
    )


def test_logs_have_retention():
    make_template().has_resource_properties(
        "AWS::Logs::LogGroup", {"RetentionInDays": 14}
    )


def test_no_create_table_permission():
    template = make_template()
    policies = template.find_resources("AWS::IAM::Policy")
    actions = str(policies)
    assert "dynamodb:CreateTable" not in actions
    assert "ssm:GetParameter" in actions


def test_github_role_trusts_only_the_repo_and_branch():
    app = cdk.App()
    stack = GithubDeployStack(app, "Gh", repo="me/repo", branch="main")
    template = Template.from_stack(stack)
    template.resource_count_is("AWS::IAM::OIDCProvider", 1)
    template.has_resource_properties(
        "AWS::IAM::Role",
        {
            "AssumeRolePolicyDocument": {
                "Statement": [
                    Match.object_like(
                        {
                            "Action": "sts:AssumeRoleWithWebIdentity",
                            "Condition": {
                                "StringEquals": {
                                    "token.actions.githubusercontent.com:aud": (
                                        "sts.amazonaws.com"
                                    ),
                                    "token.actions.githubusercontent.com:sub": (
                                        "repo:me/repo:ref:refs/heads/main"
                                    ),
                                }
                            },
                        }
                    )
                ]
            }
        },
    )


def test_github_role_can_only_assume_cdk_roles():
    app = cdk.App()
    template = Template.from_stack(GithubDeployStack(app, "Gh", repo="me/repo"))
    policies = template.find_resources("AWS::IAM::Policy")
    statements = [
        s
        for p in policies.values()
        for s in p["Properties"]["PolicyDocument"]["Statement"]
    ]
    assert [s["Action"] for s in statements] == ["sts:AssumeRole"]
    assert "role/cdk-*" in str(statements[0]["Resource"])
