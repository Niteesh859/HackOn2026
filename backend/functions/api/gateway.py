"""A1-A5 API Gateway HTTP API payload v2. No demo authentication in Lambda."""
from apig_wsgi import make_lambda_handler

from .handler import create_app

lambda_handler = make_lambda_handler(create_app())
