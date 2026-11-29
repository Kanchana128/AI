import json
from io import BytesIO
from urllib.parse import urlsplit

from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Response

from app import app

MAX_CONTENT_LENGTH = app.config["MAX_CONTENT_LENGTH"]


def handle(url, method, headers, body):
    parsed = urlsplit(url)
    builder = EnvironBuilder(
        path=parsed.path,
        base_url=f"{parsed.scheme}://{parsed.netloc}",
        query_string=parsed.query,
        method=method,
        headers=json.loads(headers),
        input_stream=BytesIO(body.to_bytes()),
    )
    try:
        response = Response.from_app(app.wsgi_app, builder.get_environ())
        try:
            return response.status_code, response.headers.to_wsgi_list(), response.get_data()
        finally:
            response.close()
    finally:
        builder.close()
