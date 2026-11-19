import aws_cdk as cdk
from bundling import bundled_code
from stack import FreeGamesStack, GithubDeployStack

app = cdk.App()
FreeGamesStack(app, "FreeGamesNotify", code=bundled_code())

# One-off: the role GitHub Actions uses to deploy (see GithubDeployStack).
#   cdk deploy FreeGamesNotifyGithub -c github_repo=owner/repo
if github_repo := app.node.try_get_context("github_repo"):
    GithubDeployStack(app, "FreeGamesNotifyGithub", repo=github_repo)
app.synth()
