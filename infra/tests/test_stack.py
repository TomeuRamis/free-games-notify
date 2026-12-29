import json
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_lambda as lambda_
from aws_cdk.assertions import Match, Template
from stack import BOUNDARY_POLICY, TOKEN_PARAMETER, DeployUserStack, FreeGamesStack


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
            "Timeout": 900,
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


def test_failed_run_raises_an_alarm():
    template = make_template()
    template.has_resource_properties(
        "AWS::CloudWatch::Alarm",
        {
            "Namespace": "AWS/Lambda",
            "MetricName": "Errors",
            "Statistic": "Sum",
            "Threshold": 1,
            "TreatMissingData": "notBreaching",
            "AlarmActions": [Match.any_value()],
        },
    )
    # The email is subscribed by hand, never in the repo.
    template.resource_count_is("AWS::SNS::Subscription", 0)


def test_no_create_table_permission():
    template = make_template()
    policies = template.find_resources("AWS::IAM::Policy")
    actions = str(policies)
    assert "dynamodb:CreateTable" not in actions
    assert "ssm:GetParameter" in actions


def test_deploy_user_can_only_assume_cdk_roles():
    app = cdk.App()
    template = Template.from_stack(DeployUserStack(app, "User"))
    template.resource_count_is("AWS::IAM::User", 1)
    policies = template.find_resources("AWS::IAM::Policy")
    statements = [
        s
        for p in policies.values()
        for s in p["Properties"]["PolicyDocument"]["Statement"]
    ]
    assert [s["Action"] for s in statements] == ["sts:AssumeRole"]
    resources = str(statements[0]["Resource"])
    assert "cdk-hnb659fds-deploy-role-" in resources
    assert "cdk-hnb659fds-file-publishing-role-" in resources
    assert "*" not in resources
    # No access key in the template: it would be stored in plain text.
    template.resource_count_is("AWS::IAM::AccessKey", 0)


POLICIES = Path(__file__).resolve().parent.parent / "policies"


def load_policy(name: str) -> dict[str, dict]:
    """Return the statements of a policy file by `Sid`."""
    document = json.loads((POLICIES / name).read_text(encoding="utf-8"))
    return {s["Sid"]: s for s in document["Statement"]}


def as_list(value: str | list[str]) -> list[str]:
    return [value] if isinstance(value, str) else value


def test_every_role_has_the_boundary():
    roles = make_template().find_resources("AWS::IAM::Role")
    assert roles
    for role in roles.values():
        boundary = str(role["Properties"]["PermissionsBoundary"])
        assert f"policy/{BOUNDARY_POLICY}" in boundary


def test_boundary_covers_what_the_function_is_granted():
    allowed = {
        action
        for s in load_policy("lambda-boundary.json").values()
        for action in as_list(s["Action"])
    }
    granted = {
        action
        for p in make_template().find_resources("AWS::IAM::Policy").values()
        for s in p["Properties"]["PolicyDocument"]["Statement"]
        for action in as_list(s["Action"])
    }
    assert granted <= allowed


def test_deployments_cannot_escalate_their_permissions():
    statements = load_policy("cfn-execution.json")
    granting = {"iam:CreateRole", "iam:PutRolePolicy", "iam:AttachRolePolicy"}
    for sid, statement in statements.items():
        actions = as_list(statement["Action"])
        assert not {"*", "iam:*"} & set(actions)
        if granting & set(actions):
            condition = statement["Condition"]["StringLike"]["iam:PermissionsBoundary"]
            assert condition.endswith(f":policy/{BOUNDARY_POLICY}"), sid
        if any(a.startswith("iam:") for a in actions):
            assert statement["Resource"] == "arn:aws:iam::*:role/FreeGamesNotify-*"
