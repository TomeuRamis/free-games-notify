import aws_cdk as cdk
from bundling import bundled_code
from stack import FreeGamesStack

app = cdk.App()
FreeGamesStack(app, "FreeGamesNotify", code=bundled_code())
app.synth()
