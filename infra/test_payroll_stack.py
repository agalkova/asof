import tempfile
import unittest
from pathlib import Path

from aws_cdk import App
from aws_cdk.assertions import Match, Template

from payroll_stack import PayrollStack


class PayrollStackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        root = Path(temporary.name)
        asset = root / "asset"
        asset.mkdir()
        (asset / "placeholder.txt").touch()
        app = App(outdir=str(root / "out"))
        stack = PayrollStack(app, "TestPayroll", asset_path=asset)
        cls.template = Template.from_stack(stack)

    def test_exposes_one_authenticated_get_route(self):
        self.template.resource_count_is("AWS::ApiGatewayV2::Route", 1)
        self.template.has_resource_properties(
            "AWS::ApiGatewayV2::Route",
            {
                "RouteKey": "GET /series/PAYEMS/observations/{observation_date}/value",
                "AuthorizationType": "AWS_IAM",
            },
        )
        self.template.has_resource_properties(
            "AWS::ApiGatewayV2::Integration",
            {
                "PayloadFormatVersion": "2.0",
            },
        )
        self.template.has_resource_properties(
            "AWS::Lambda::Function",
            {
                "Handler": "asof.lambda_read.handler",
                "Runtime": "python3.13",
                "Environment": {
                    "Variables": {"ASOF_DYNAMODB_TABLE": {"Ref": "RevisionTableName"}}
                },
            },
        )

    def test_execution_policy_only_reads_payroll_keys_from_the_supplied_table(self):
        self.template.resource_count_is("AWS::DynamoDB::Table", 0)
        self.template.resource_count_is("AWS::IAM::Policy", 1)
        self.template.has_resource_properties(
            "AWS::IAM::Policy",
            {
                "PolicyDocument": {
                    "Statement": Match.exact(
                        [
                            {
                                "Effect": "Allow",
                                "Action": ["dynamodb:GetItem", "dynamodb:Query"],
                                "Resource": {
                                    "Fn::Join": [
                                        "",
                                        [
                                            "arn:",
                                            {"Ref": "AWS::Partition"},
                                            ":dynamodb:",
                                            {"Ref": "AWS::Region"},
                                            ":",
                                            {"Ref": "AWS::AccountId"},
                                            ":table/",
                                            {"Ref": "RevisionTableName"},
                                        ],
                                    ]
                                },
                                "Condition": {
                                    "ForAllValues:StringLike": {
                                        "dynamodb:LeadingKeys": [
                                            "SERIES#PAYEMS",
                                            "SERIES#PAYEMS#OBS#*",
                                        ],
                                    },
                                    "Null": {"dynamodb:LeadingKeys": "false"},
                                },
                            }
                        ]
                    )
                },
            },
        )
