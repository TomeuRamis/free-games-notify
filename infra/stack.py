from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from constructs import Construct

# SSM SecureString holding the bot token. CloudFormation cannot create
# SecureStrings, so create it once by hand (see README).
TOKEN_PARAMETER = "/free-games-notify/telegram-bot-token"


class FreeGamesStack(Stack):
    """Free-tier stack: DynamoDB table + Lambda run every 6 hours.

    Args:
        code: the Lambda code (zip with `src/` and its dependencies).
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        code: lambda_.Code,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Same schema as src/dynamo_setup.py. Provisioned 1/1 stays inside the
        # always-free tier (on-demand does not).
        table = dynamodb.Table(
            self,
            "Table",
            partition_key=dynamodb.Attribute(
                name="pk", type=dynamodb.AttributeType.STRING
            ),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PROVISIONED,
            read_capacity=1,
            write_capacity=1,
            removal_policy=RemovalPolicy.DESTROY,  # test project: destroy = clean up
        )

        function = lambda_.Function(
            self,
            "Function",
            runtime=lambda_.Runtime.PYTHON_3_13,
            architecture=lambda_.Architecture.X86_64,
            handler="handler.lambda_handler",
            code=code,
            timeout=Duration.seconds(60),
            memory_size=256,
            retry_attempts=0,  # the next scheduled run is the retry
            log_group=logs.LogGroup(
                self,
                "Logs",
                retention=logs.RetentionDays.TWO_WEEKS,
                removal_policy=RemovalPolicy.DESTROY,
            ),
            environment={
                "STORAGE_BACKEND": "dynamodb",
                "DYNAMODB_TABLE": table.table_name,
                "DYNAMODB_CREATE_TABLE": "false",  # this stack owns the table
                "TELEGRAM_BOT_API_KEY_PARAM": TOKEN_PARAMETER,
            },
        )

        table.grant(
            function,
            "dynamodb:DescribeTable",
            "dynamodb:GetItem",
            "dynamodb:PutItem",
            "dynamodb:DeleteItem",
            "dynamodb:Query",
        )
        function.add_to_role_policy(
            iam.PolicyStatement(
                actions=["ssm:GetParameter"],
                resources=[
                    self.format_arn(
                        service="ssm",
                        resource="parameter",
                        resource_name=TOKEN_PARAMETER.lstrip("/"),
                    )
                ],
            )
        )

        events.Rule(
            self,
            "Schedule",
            schedule=events.Schedule.rate(Duration.hours(6)),
            targets=[targets.LambdaFunction(function)],  # pyright: ignore[reportArgumentType]
        )

        CfnOutput(self, "FunctionName", value=function.function_name)
        CfnOutput(self, "TableName", value=table.table_name)


class GithubDeployStack(Stack):
    """Lets GitHub Actions deploy the app stack without stored AWS keys (OIDC).

    Creates the GitHub OIDC identity provider and a role that only workflows of
    `repo` running on `branch` can assume. The role can do nothing but assume the
    CDK bootstrap roles, which hold the real deploy permissions.

    Deploy it once by hand (an account can have only one GitHub OIDC provider;
    if one exists already, import it instead of creating another):

        cdk deploy FreeGamesNotifyGithub -c github_repo=owner/repo

    Args:
        repo: GitHub repository as `owner/name`.
        branch: the only branch allowed to deploy.
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        repo: str,
        branch: str = "main",
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        provider = iam.CfnOIDCProvider(
            self,
            "GithubProvider",
            url="https://token.actions.githubusercontent.com",
            client_id_list=["sts.amazonaws.com"],
        )
        role = iam.Role(
            self,
            "DeployRole",
            description=f"GitHub Actions deploys of {repo} ({branch})",
            max_session_duration=Duration.hours(1),
            assumed_by=iam.FederatedPrincipal(  # pyright: ignore[reportArgumentType]
                provider.attr_arn,
                {
                    "StringEquals": {
                        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
                        "token.actions.githubusercontent.com:sub": (
                            f"repo:{repo}:ref:refs/heads/{branch}"
                        ),
                    }
                },
                "sts:AssumeRoleWithWebIdentity",
            ),
        )
        # `cdk deploy` assumes the roles created by `cdk bootstrap`.
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[f"arn:aws:iam::{self.account}:role/cdk-*"],
            )
        )
        CfnOutput(self, "RoleArn", value=role.role_arn)
