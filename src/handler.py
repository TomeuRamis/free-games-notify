import logging

from main import run


def lambda_handler(event: object, context: object) -> None:
    """AWS Lambda entry point: run one check.

    Errors propagate so Lambda records the invocation as failed.
    """
    logging.getLogger().setLevel(logging.INFO)
    run()
