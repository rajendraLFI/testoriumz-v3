"""Prints the API's OpenAPI schema, for the web app's generated hooks (`pnpm api:gen`)."""

import json

from testoriumz.config import Settings
from testoriumz.main import create_app

if __name__ == "__main__":
    print(json.dumps(create_app(Settings(_env_file=None)).openapi(), indent=2))
