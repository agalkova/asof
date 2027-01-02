"""Synthesize the AsOf revision table and read API stacks."""

from pathlib import Path

from aws_cdk import App
from maintenance_stack import MaintenanceStack
from payroll_stack import PayrollStack
from revision_table_stack import RevisionTableStack

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    app = App()
    RevisionTableStack(app, "AsOfRevisionData")
    PayrollStack(app, "AsOfPayrollRead", asset_path=root / ".build" / "payroll-lambda")
    MaintenanceStack(
        app, "AsOfPayrollMaintenance", asset_path=root / ".build" / "payroll-lambda"
    )
    app.synth()
