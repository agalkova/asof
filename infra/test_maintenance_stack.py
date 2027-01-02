import tempfile
import unittest
from pathlib import Path

from aws_cdk import App
from aws_cdk.assertions import Template
from maintenance_stack import MaintenanceStack


class MaintenanceStackTests(unittest.TestCase):
    def test_jobs_have_disabled_schedules_and_separate_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            asset = root / "asset"
            asset.mkdir()
            (asset / "placeholder.txt").touch()
            template = Template.from_stack(
                MaintenanceStack(
                    App(outdir=str(root / "out")), "Maintenance", asset_path=asset
                )
            )
        template.resource_count_is("AWS::Lambda::Function", 2)
        template.resource_count_is("AWS::Scheduler::Schedule", 2)
        template.resource_count_is("AWS::Lambda::EventInvokeConfig", 2)
        for resource in template.find_resources("AWS::Scheduler::Schedule").values():
            properties = resource["Properties"]
            self.assertEqual(properties["State"], "DISABLED")
            self.assertIn("DeadLetterConfig", properties["Target"])

        resources = template.to_json()["Resources"]
        for function in template.find_resources("AWS::Lambda::Function").values():
            properties = function["Properties"]
            role = properties["Role"]["Fn::GetAtt"][0]
            statements = [
                statement
                for resource in resources.values()
                if resource["Type"] == "AWS::IAM::Policy"
                and {"Ref": role} in resource["Properties"]["Roles"]
                for statement in resource["Properties"]["PolicyDocument"]["Statement"]
            ]
            (dynamodb,) = [s for s in statements if "dynamodb:GetItem" in s["Action"]]
            self.assertEqual(
                dynamodb["Condition"]["ForAllValues:StringLike"],
                {
                    "dynamodb:LeadingKeys": ["SERIES#PAYEMS", "SERIES#PAYEMS#OBS#*"],
                },
            )
            actions = set(dynamodb["Action"])
            can_read_secret = any(s["Action"] == "ssm:GetParameter" for s in statements)
            if properties["Handler"].endswith(".sync_handler"):
                self.assertTrue(can_read_secret)
                self.assertEqual(
                    actions,
                    {
                        "dynamodb:GetItem",
                        "dynamodb:Query",
                        "dynamodb:PutItem",
                        "dynamodb:UpdateItem",
                        "dynamodb:BatchWriteItem",
                    },
                )
            else:
                self.assertFalse(can_read_secret)
                self.assertEqual(
                    actions,
                    {
                        "dynamodb:GetItem",
                        "dynamodb:Query",
                        "dynamodb:UpdateItem",
                        "dynamodb:DeleteItem",
                        "dynamodb:ConditionCheckItem",
                        "dynamodb:BatchWriteItem",
                    },
                )
