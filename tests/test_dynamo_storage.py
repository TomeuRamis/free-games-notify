import boto3
import pytest
from moto import mock_aws
from test_storage import make_game

from dynamo_storage import DynamoStorage
from storage import StorageError

TABLE = "test-table"


def create_table():
    boto3.client("dynamodb", region_name="us-east-1").create_table(
        TableName=TABLE,
        KeySchema=[
            {"AttributeName": "pk", "KeyType": "HASH"},
            {"AttributeName": "sk", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "pk", "AttributeType": "S"},
            {"AttributeName": "sk", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )


@pytest.fixture(autouse=True)
def aws(monkeypatch):
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    with mock_aws():
        yield


@pytest.fixture
def storage():
    create_table()
    s = DynamoStorage(TABLE, region="us-east-1")
    s.check()
    return s


def test_empty_storage(storage):
    assert storage.list_chats() == []
    assert not storage.has_game("abc", make_game().start)


def test_save_and_has_game_is_idempotent(storage):
    game = make_game()
    storage.save_game(game)
    storage.save_game(game)
    assert storage.has_game(game.id, game.start)


def test_same_game_new_promotion_is_new(storage):
    storage.save_game(make_game(1))
    assert not storage.has_game("abc", make_game(15).start)


def test_add_chat_reports_new_and_remove_chat(storage):
    assert storage.add_chat(-100) is True
    assert storage.add_chat(-100) is False
    assert storage.add_chat(5) is True
    assert storage.list_chats() == [-100, 5]
    storage.remove_chat(-100)
    storage.remove_chat(-100)
    assert storage.list_chats() == [5]


def test_games_and_chats_do_not_mix(storage):
    storage.save_game(make_game())
    assert storage.list_chats() == []


def test_list_chats_paginates(storage):
    for i in range(1, 301):
        storage.add_chat(i)
    assert storage.list_chats() == list(range(1, 301))


def test_check_missing_table():
    s = DynamoStorage("nope", region="us-east-1")
    with pytest.raises(StorageError, match="does not exist"):
        s.check()


def test_check_no_region(monkeypatch):
    monkeypatch.delenv("AWS_DEFAULT_REGION", raising=False)
    monkeypatch.setenv("AWS_CONFIG_FILE", "/nonexistent")
    with pytest.raises(StorageError, match="region"):
        DynamoStorage(TABLE).check()
