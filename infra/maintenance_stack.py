"""Opt-in PAYEMS refresh and cleanup schedules."""

from pathlib import Path

from aws_cdk import CfnParameter, Duration, RemovalPolicy, Stack
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_destinations as destinations
from aws_cdk import aws_logs as logs
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_scheduler_targets as targets
from aws_cdk import aws_sqs as sqs
from constructs import Construct


class MaintenanceStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, *, asset_path: Path
    ) -> None:
        super().__init__(scope, construct_id)
        table = CfnParameter(
            self, "RevisionTableName", allowed_pattern=r"[A-Za-z0-9_.-]{3,255}"
        )
        key = CfnParameter(
            self, "FredKeyParameterName", allowed_pattern=r"/[A-Za-z0-9_./-]+"
        )
        table_arn = self.format_arn(
            service="dynamodb", resource="table", resource_name=table.value_as_string
        )
        code = lambda_.Code.from_asset(str(asset_path))

        sync = self._add_job(
            "Sync",
            "sync_handler",
            code,
            table.value_as_string,
            timeout_minutes=8,
            interval_hours=24,
            extra_env={"ASOF_FRED_KEY_PARAMETER": key.value_as_string},
        )
        cleanup = self._add_job(
            "Cleanup",
            "cleanup_handler",
            code,
            table.value_as_string,
            timeout_minutes=14,
            interval_hours=6,
        )
        for function, write_actions in (
            (sync, ["PutItem", "UpdateItem", "BatchWriteItem"]),
            (
                cleanup,
                ["UpdateItem", "DeleteItem", "ConditionCheckItem", "BatchWriteItem"],
            ),
        ):
            function.add_to_role_policy(
                iam.PolicyStatement(
                    actions=[
                        f"dynamodb:{action}"
                        for action in ("GetItem", "Query", *write_actions)
                    ],
                    resources=[table_arn],
                    conditions={
                        "ForAllValues:StringLike": {
                            "dynamodb:LeadingKeys": [
                                "SERIES#PAYEMS",
                                "SERIES#PAYEMS#OBS#*",
                            ],
                        },
                        "Null": {"dynamodb:LeadingKeys": "false"},
                    },
                )
            )
        sync.add_to_role_policy(
            iam.PolicyStatement(
                actions=["ssm:GetParameter"],
                resources=[
                    self.format_arn(
                        service="ssm", resource=f"parameter{key.value_as_string}"
                    )
                ],
            )
        )

    def _add_job(
        self,
        name: str,
        handler: str,
        code: lambda_.Code,
        table_name: str,
        *,
        timeout_minutes: int,
        interval_hours: int,
        extra_env: dict[str, str] | None = None,
    ) -> lambda_.Function:
        log_group = logs.LogGroup(
            self,
            f"{name}Logs",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )
        failures = sqs.Queue(
            self,
            f"{name}Failures",
            encryption=sqs.QueueEncryption.SQS_MANAGED,
            retention_period=Duration.days(14),
            enforce_ssl=True,
        )
        function = lambda_.Function(
            self,
            name,
            runtime=lambda_.Runtime.PYTHON_3_13,
            architecture=lambda_.Architecture.X86_64,
            handler=f"asof.lambda_maintenance.{handler}",
            code=code,
            environment={"ASOF_DYNAMODB_TABLE": table_name, **(extra_env or {})},
            timeout=Duration.minutes(timeout_minutes),
            memory_size=256,
            reserved_concurrent_executions=1,
            log_group=log_group,
            retry_attempts=1,
            max_event_age=Duration.hours(1),
            on_failure=destinations.SqsDestination(failures),
        )
        scheduler.Schedule(
            self,
            f"{name}Schedule",
            enabled=False,
            schedule=scheduler.ScheduleExpression.rate(Duration.hours(interval_hours)),
            target=targets.LambdaInvoke(
                function,
                dead_letter_queue=failures,
                retry_attempts=2,
                max_event_age=Duration.hours(1),
            ),
        )
        return function
