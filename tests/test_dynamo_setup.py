import pytest
from moto import mock_aws
from test_storage import make_game

from dynamo_setup import ensure_table
from dynamo_storage import DynamoStorage
from storage import StorageError


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        yield


def test_creates_missing_table_then_is_a_noop():
    storage = DynamoStorage("new-table", region="us-east-1")
    assert ensure_table(storage.table) is True
    assert ensure_table(storage.table) is False
    storage.check()


def test_created_table_works_with_storage():
    storage = DynamoStorage("new-table", region="us-east-1")
    ensure_table(storage.table)
    assert storage.add_chat(1) is True
    storage.save_game(make_game())
    assert storage.has_game("abc", make_game().start)
    assert storage.list_chats() == [1]


def test_existing_table_is_left_alone():
    storage = DynamoStorage("t", region="us-east-1")
    ensure_table(storage.table)
    storage.add_chat(1)
    assert ensure_table(DynamoStorage("t", region="us-east-1").table) is False
    assert storage.list_chats() == [1]


def test_unreachable_dynamodb_raises_storage_error():
    storage = DynamoStorage("t", region="us-east-1", endpoint_url="http://127.0.0.1:1")
    with pytest.raises(StorageError):
        ensure_table(storage.table)
