from aws_cdk import CfnOutput, Duration, PermissionsBoundary, RemovalPolicy, Stack
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_sns as sns
from constructs import Construct

# SSM SecureString holding the bot token. CloudFormation cannot create
# SecureStrings, so create it once by hand (see README).
TOKEN_PARAMETER = "/free-games-notify/telegram-bot-token"

# Managed policy (policies/lambda-boundary.json, created by hand once) that caps what
# the function role can ever do, whatever a deployment grants it. The restricted
# deploy permissions (policies/cfn-execution.json) only allow roles that carry it.
BOUNDARY_POLICY = "free-games-notify-boundary"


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
        super().__init__(
            scope,
            construct_id,
            permissions_boundary=PermissionsBoundary.from_name(BOUNDARY_POLICY),
            **kwargs,
        )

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
            # Room to message every chat (telegram_bot.MAX_CHATS) at ~0.2 s each, for
            # a few games. A timeout mid-run would repeat the messages next time.
            timeout=Duration.minutes(15),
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

        # Subscribe by hand (see docs/DEPLOYMENT.md): the address stays out of the repo.
        alarm_topic = sns.Topic(self, "AlarmTopic")
        alarm = function.metric_errors(period=Duration.hours(1)).create_alarm(
            self,
            "FailedRun",
            alarm_description="A free-games-notify run failed: check the Lambda logs in CloudWatch",
            threshold=1,
            evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        )
        alarm.add_alarm_action(cw_actions.SnsAction(alarm_topic))  # pyright: ignore[reportArgumentType]

        CfnOutput(self, "FunctionName", value=function.function_name)
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "AlarmTopicArn", value=alarm_topic.topic_arn)


class DeployUserStack(Stack):
    """IAM user whose access keys GitHub Actions uses to deploy the app stack.

    Used because the account's organization blocks creating an OIDC provider
    (the keyless option). The user has no permissions of its own except
    assuming the two CDK bootstrap roles a deployment needs (deploy and file
    publishing, in this region only). CloudFormation then acts with the execution
    role, limited by policies/cfn-execution.json.
    Create its access key by hand (CloudFormation would leak the secret) and
    store it as GitHub secrets; rotate it from time to time:

        cdk deploy FreeGamesNotifyDeployUser
        aws iam create-access-key --user-name <UserName output>
    """

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        user = iam.User(self, "DeployUser")
        # `cdk deploy` assumes these roles, created by `cdk bootstrap`.
        user.add_to_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[
                    f"arn:aws:iam::{self.account}:role/"
                    f"cdk-hnb659fds-{role}-role-{self.account}-{self.region}"
                    for role in ("deploy", "file-publishing")
                ],
            )
        )
        CfnOutput(self, "UserName", value=user.user_name)
