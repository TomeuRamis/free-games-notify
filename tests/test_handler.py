import boto3
import pytest
from moto import mock_aws

import handler
import main as main_module
from config import ConfigError, get_ssm_parameter


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        yield


def test_get_ssm_parameter():
    boto3.client("ssm", region_name="us-east-1").put_parameter(
        Name="/bot/token", Value="secret", Type="SecureString"
    )
    assert get_ssm_parameter("/bot/token", "us-east-1") == "secret"


def test_get_ssm_parameter_missing_raises_config_error():
    with pytest.raises(ConfigError, match="/nope"):
        get_ssm_parameter("/nope", "us-east-1")


def test_lambda_handler_runs_a_check(monkeypatch):
    calls = []
    monkeypatch.setattr(handler, "run", lambda: calls.append(1))
    handler.lambda_handler({}, None)
    assert calls == [1]


def test_lambda_handler_propagates_errors(monkeypatch):
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY", "")
    monkeypatch.setattr(main_module, "TELEGRAM_BOT_API_KEY_PARAM", None)
    with pytest.raises(ConfigError):
        handler.lambda_handler({}, None)
