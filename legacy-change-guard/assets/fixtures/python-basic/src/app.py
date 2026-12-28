from __future__ import annotations

import json


def app(environ, start_response):
    if environ["PATH_INFO"] == "/order" and environ["REQUEST_METHOD"] == "POST":
        payload = json.load(environ["wsgi.input"])
        status = "201 Created"
        body = {"total": payload["price"] * payload["quantity"], "currency": "USD"}
    elif environ["PATH_INFO"] == "/error":
        status = "422 Unprocessable Entity"
        body = {"error": {"name": "OrderError", "message": "Invalid order"}}
    else:
        status = "404 Not Found"
        body = {"error": "not found"}
    encoded = json.dumps(body).encode("utf-8")
    start_response(status, [("content-type", "application/json; charset=utf-8"), ("x-contract", "v1"), ("content-length", str(len(encoded)))])
    return [encoded]
