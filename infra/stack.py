from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import (
    aws_budgets as budgets,
)
from aws_cdk import (
    aws_dynamodb as dynamodb,
)
from aws_cdk import (
    aws_events as events,
)
from aws_cdk import (
    aws_events_targets as targets,
)
from aws_cdk import (
    aws_iam as iam,
)
from aws_cdk import (
    aws_lambda as lambda_,
)
from aws_cdk import (
    aws_logs as logs,
)
from constructs import Construct

# SSM SecureString holding the bot token. CloudFormation cannot create
# SecureStrings, so create it once by hand (see README).
TOKEN_PARAMETER = "/free-games-notify/telegram-bot-token"


class FreeGamesStack(Stack):
    """Free-tier stack: DynamoDB table + Lambda run every 6 hours.

    Args:
        code: the Lambda code (zip with `src/` and its dependencies).
        alert_email: if given, a $1/month AWS Budget alert is sent to it.
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        code: lambda_.Code,
        alert_email: str | None = None,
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

        if alert_email:
            budgets.CfnBudget(
                self,
                "Budget",
                budget=budgets.CfnBudget.BudgetDataProperty(
                    budget_type="COST",
                    time_unit="MONTHLY",
                    budget_limit=budgets.CfnBudget.SpendProperty(amount=1, unit="USD"),
                ),
                notifications_with_subscribers=[
                    budgets.CfnBudget.NotificationWithSubscribersProperty(
                        notification=budgets.CfnBudget.NotificationProperty(
                            notification_type="ACTUAL",
                            comparison_operator="GREATER_THAN",
                            threshold=80,
                            threshold_type="PERCENTAGE",
                        ),
                        subscribers=[
                            budgets.CfnBudget.SubscriberProperty(
                                subscription_type="EMAIL", address=alert_email
                            )
                        ],
                    )
                ],
            )

        CfnOutput(self, "FunctionName", value=function.function_name)
        CfnOutput(self, "TableName", value=table.table_name)
