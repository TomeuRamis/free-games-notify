import aws_cdk as cdk
from bundling import bundled_code
from stack import DeployUserStack, FreeGamesStack

app = cdk.App()
FreeGamesStack(app, "FreeGamesNotify", code=bundled_code())

# One-off: the IAM user the GitHub Actions deploy workflow logs in as.
#   cdk deploy FreeGamesNotifyDeployUser -c deploy_user=true
if app.node.try_get_context("deploy_user"):
    DeployUserStack(app, "FreeGamesNotifyDeployUser")
app.synth()
