import os


def agent_handler():
    """A4. Deployment supplies a Python module and callable, never the event."""
    from importlib import import_module
    module, name = os.environ["AGENT_HANDLER"].split(":")
    return getattr(import_module(module), name)


def s3_resource(**options):
    import boto3
    from botocore.config import Config
    return boto3.resource("s3", config=Config(signature_version="s3v4"), **options)


def resources():
    import boto3
    from .recipes_table import Dynamo
    return (Dynamo(boto3.resource("dynamodb").Table(os.environ["RECIPES_TABLE"])),
            s3_resource().Bucket(os.environ["AUDIO_BUCKET"]))


def settings():
    return os.environ["COGNITO_CLIENT_ID"], os.environ["FRONTEND_ORIGIN"]
