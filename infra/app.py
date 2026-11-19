import aws_cdk as cdk
from bundling import bundled_code
from stack import FreeGamesStack

app = cdk.App()
FreeGamesStack(
    app,
    "FreeGamesNotify",
    code=bundled_code(),
    # Optional budget alert: cdk deploy -c alert_email=you@example.com
    alert_email=app.node.try_get_context("alert_email"),
)
app.synth()
