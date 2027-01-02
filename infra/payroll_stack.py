"""One IAM-protected API Gateway route and its DynamoDB reader."""

from pathlib import Path

from aws_cdk import CfnOutput, CfnParameter, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as gateway
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk.aws_apigatewayv2_authorizers import HttpIamAuthorizer
from aws_cdk.aws_apigatewayv2_integrations import HttpLambdaIntegration
from constructs import Construct


class PayrollStack(Stack):
    def __init__(
        self, scope: Construct, construct_id: str, *, asset_path: Path
    ) -> None:
        super().__init__(scope, construct_id)
        table = CfnParameter(
            self,
            "RevisionTableName",
            allowed_pattern=r"[A-Za-z0-9_.-]{3,255}",
            description="Existing AsOf revision table in this account and region",
        )
        log_group = logs.LogGroup(
            self,
            "ReadLogs",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )
        reader = lambda_.Function(
            self,
            "PayrollReader",
            runtime=lambda_.Runtime.PYTHON_3_13,
            architecture=lambda_.Architecture.X86_64,
            handler="asof.lambda_read.handler",
            code=lambda_.Code.from_asset(str(asset_path)),
            environment={"ASOF_DYNAMODB_TABLE": table.value_as_string},
            memory_size=256,
            timeout=Duration.seconds(10),
            log_group=log_group,
        )
        reader.add_to_role_policy(
            iam.PolicyStatement(
                actions=["dynamodb:GetItem", "dynamodb:Query"],
                resources=[
                    self.format_arn(
                        service="dynamodb",
                        resource="table",
                        resource_name=table.value_as_string,
                    )
                ],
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
        api = gateway.HttpApi(self, "PayrollApi", create_default_stage=False)
        api.add_routes(
            path="/series/PAYEMS/observations/{observation_date}/value",
            methods=[gateway.HttpMethod.GET],
            integration=HttpLambdaIntegration(
                "PayrollIntegration",
                reader,
                payload_format_version=gateway.PayloadFormatVersion.VERSION_2_0,
                # The API has one route. Its concrete paths contain dates, not "{observation_date}".
                scope_permission_to_route=False,
            ),
            authorizer=HttpIamAuthorizer(),
        )
        stage = api.add_stage(
            "$default",
            auto_deploy=True,
            throttle=gateway.ThrottleSettings(rate_limit=5, burst_limit=10),
        )
        CfnOutput(self, "ApiUrl", value=stage.url)
