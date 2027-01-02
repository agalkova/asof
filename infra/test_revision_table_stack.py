import unittest

from aws_cdk import App
from aws_cdk.assertions import Template
from revision_table_stack import RevisionTableStack


class RevisionTableTests(unittest.TestCase):
    def test_table_matches_the_adapter_and_is_protected(self):
        app = App()
        stack = RevisionTableStack(app, "TestRevisionData")
        self.assertTrue(stack.termination_protection)
        template = Template.from_stack(stack)
        template.resource_count_is("AWS::DynamoDB::Table", 1)
        template.has_resource(
            "AWS::DynamoDB::Table",
            {
                "DeletionPolicy": "Retain",
                "UpdateReplacePolicy": "Retain",
                "Properties": {
                    "BillingMode": "PAY_PER_REQUEST",
                    "DeletionProtectionEnabled": True,
                    "SSESpecification": {"SSEEnabled": True},
                    "AttributeDefinitions": [
                        {"AttributeName": "pk", "AttributeType": "S"},
                        {"AttributeName": "sk", "AttributeType": "S"},
                    ],
                    "KeySchema": [
                        {"AttributeName": "pk", "KeyType": "HASH"},
                        {"AttributeName": "sk", "KeyType": "RANGE"},
                    ],
                },
            },
        )
