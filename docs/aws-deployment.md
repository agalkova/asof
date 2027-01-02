# Manual AWS deployment

The [deployment workflow](../.github/workflows/deploy-aws.yml) runs only when
dispatched from `main` in `agalkova/asof`. It tests the application and
infrastructure, builds the Lambda package, and synthesizes the CDK assembly
without AWS credentials. The deployment job waits for approval in the
`aws-production` environment and uses that run's tested assembly.

## Before the first run

1. In GitHub, configure the `aws-production` environment to allow only the
   `main` branch, require a reviewer, and disable administrator bypass.
   Add a second eligible reviewer before turning on prevention of self-review.
2. In the chosen AWS account and region, review the three templates and
   bootstrap CDK with permissions appropriate for AsOf. Set up the GitHub
   OIDC provider and a dedicated deployment role. Give that role access
   to assume the CDK bootstrap roles required for publishing and deploying
   in that account and region. Review the CloudFormation execution role's
   permissions separately. This workflow does not bootstrap the account.
3. Create the FRED key as an SSM SecureString using the default SSM key.
   Set these environment variables in GitHub's `aws-production` settings:

   | Variable | Value |
   | --- | --- |
   | `AWS_ACCOUNT_ID` | Target AWS account ID |
   | `AWS_REGION` | Target AWS region |
   | `AWS_DEPLOY_ROLE_ARN` | ARN of the dedicated OIDC role |
   | `FRED_KEY_PARAMETER_NAME` | Full SSM parameter path, starting with `/` |

Use `https://token.actions.githubusercontent.com` as the provider URL. In the
role trust policy, allow `sts:AssumeRoleWithWebIdentity` from that provider
with these exact `StringEquals` conditions:

```json
{
  "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
  "token.actions.githubusercontent.com:sub": "repo:agalkova@102418832/asof@1429939964:environment:aws-production"
}
```

This repository uses GitHub's immutable subject format. The GitHub environment
branch rule limits deployment to `main` because the subject names the
environment. See [GitHub's AWS OIDC guide](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).

## What an approved run does

The workflow deploys the revision table first and uses its output to configure
the read and maintenance stacks. Both verification and deployment check that the
two schedules are disabled in the assembly. Payroll seeding and signed API smoke
tests are separate operator steps. Keep sync disabled until cleanup has been
verified and is running regularly for PAYEMS.
