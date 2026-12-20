"""A1. Cognito validates the access token before application-client checks."""
import base64
import json
from .recipes import require


def identity(token, client_id):
    import boto3
    client = boto3.client("cognito-idp")
    try:
        profile = client.get_user(AccessToken=token)
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        sub = next(a["Value"] for a in profile["UserAttributes"] if a["Name"] == "sub")
        require(isinstance(claims, dict) and claims.get("token_use") == "access"
                and claims.get("client_id") == client_id and claims.get("sub") == sub,
                "INVALID_TOKEN", 401)
        return sub
    except (client.exceptions.NotAuthorizedException, client.exceptions.InvalidParameterException,
            client.exceptions.UserNotFoundException, client.exceptions.UserNotConfirmedException,
            client.exceptions.PasswordResetRequiredException,
            ValueError, IndexError, KeyError, StopIteration):
        require(False, "INVALID_TOKEN", 401)
