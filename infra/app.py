"""Synthesize the first AsOf read-only AWS stack."""

from pathlib import Path

from aws_cdk import App

from payroll_stack import PayrollStack


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    app = App()
    PayrollStack(app, "AsOfPayrollRead", asset_path=root / ".build" / "payroll-lambda")
    app.synth()
