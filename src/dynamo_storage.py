from datetime import datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from models import FreeGame
from storage import StorageError

CHAT = "CHAT"
GAME = "GAME"


class DynamoStorage:
    """Stores games and chat IDs in a single DynamoDB table.

    The table needs a string partition key `pk` and a string sort key `sk`.
    Chats are items `pk=CHAT, sk=<chat id>`; games are items
    `pk=GAME, sk=<game id>#<promotion start>`. Credentials come from the
    standard AWS mechanisms (env vars, shared config, IAM role).
    """

    def __init__(
        self,
        table_name: str,
        region: str | None = None,
        endpoint_url: str | None = None,
    ):
        self.table_name = table_name
        try:
            resource: Any = boto3.resource(
                "dynamodb", region_name=region, endpoint_url=endpoint_url
            )
        except BotoCoreError as e:  # e.g. no region configured
            raise StorageError(f"Cannot configure DynamoDB: {e}") from e
        self.table = resource.Table(table_name)

    def check(self) -> None:
        """Raise `StorageError` if the table is unreachable or does not exist."""
        try:
            self.table.load()
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code")
            if code == "ResourceNotFoundException":
                raise StorageError(
                    f"DynamoDB table {self.table_name!r} does not exist"
                ) from e
            raise StorageError(f"Cannot access DynamoDB table: {e}") from e
        except BotoCoreError as e:  # no credentials, no region, network...
            raise StorageError(f"Cannot access DynamoDB table: {e}") from e

    @staticmethod
    def _game_key(game_id: str, start: datetime) -> dict:
        return {"pk": GAME, "sk": f"{game_id}#{start.isoformat()}"}

    def has_game(self, game_id: str, start: datetime) -> bool:
        item = self.table.get_item(Key=self._game_key(game_id, start)).get("Item")
        return item is not None

    def save_game(self, game: FreeGame) -> None:
        self.table.put_item(
            Item={
                **self._game_key(game.id, game.start),
                "namespace": game.namespace,
                "title": game.title,
                "url": game.url,
                "original_price": game.original_price,
                "start": game.start.isoformat(),
                "end": game.end.isoformat(),
            }
        )

    def list_chats(self) -> list[int]:
        kwargs = {
            "KeyConditionExpression": "pk = :pk",
            "ExpressionAttributeValues": {":pk": CHAT},
            "ProjectionExpression": "sk",
        }
        chats: list[int] = []
        while True:
            page = self.table.query(**kwargs)
            chats.extend(int(item["sk"]) for item in page["Items"])
            if "LastEvaluatedKey" not in page:
                return sorted(chats)
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def add_chat(self, chat_id: int) -> bool:
        """Register a chat atomically. Returns True if it was not registered before."""
        try:
            self.table.put_item(
                Item={"pk": CHAT, "sk": str(chat_id)},
                ConditionExpression="attribute_not_exists(pk)",
            )
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == (
                "ConditionalCheckFailedException"
            ):
                return False
            raise
        return True

    def remove_chat(self, chat_id: int) -> None:
        self.table.delete_item(Key={"pk": CHAT, "sk": str(chat_id)})
