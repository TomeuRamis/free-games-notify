from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from storage import StorageError


def ensure_table(table: Any) -> bool:
    """Create the DynamoDB table if it does not exist yet.

    The schema is the one `DynamoStorage` expects: string partition key `pk`,
    string sort key `sk`, on-demand billing. Needs `dynamodb:DescribeTable`
    and, on first run, `dynamodb:CreateTable`.

    Args:
        table: a boto3 `dynamodb.Table` resource.

    Returns:
        True if the table was created, False if it already existed.

    Raises:
        StorageError: if DynamoDB is unreachable or the table cannot be created.
    """
    try:
        try:
            table.load()
            return False
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ResourceNotFoundException":
                raise
        try:
            table.meta.client.create_table(
                TableName=table.name,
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
        except ClientError as e:
            # Another run created it in the meantime: fine.
            if e.response.get("Error", {}).get("Code") != "ResourceInUseException":
                raise
            table.wait_until_exists()
            return False
        table.wait_until_exists()
        return True
    except (ClientError, BotoCoreError) as e:
        raise StorageError(f"Cannot set up DynamoDB table {table.name!r}: {e}") from e
