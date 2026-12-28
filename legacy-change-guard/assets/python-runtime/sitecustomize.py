from __future__ import annotations

import datetime as dt
import io
import json
import os
import random
import socket
import time
import urllib.request


if os.environ.get("LCG_RANDOM_SEED"):
    random.seed(int(os.environ["LCG_RANDOM_SEED"]))

if os.environ.get("LCG_FAKE_TIME"):
    fixed = dt.datetime.fromisoformat(os.environ["LCG_FAKE_TIME"].replace("Z", "+00:00")).timestamp()
    real_datetime = dt.datetime
    real_date = dt.date
    time.time = lambda: fixed

    class FakeDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(fixed, tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(fixed)

    class FakeDate(real_date):
        @classmethod
        def today(cls):
            return cls.fromtimestamp(fixed)

    dt.datetime = FakeDateTime
    dt.date = FakeDate


original_connect = socket.socket.connect
original_getaddrinfo = socket.getaddrinfo


def guarded_getaddrinfo(host, *args, **kwargs):
    if host in {"127.0.0.1", "::1", "localhost"}:
        return original_getaddrinfo(host, *args, **kwargs)
    error = OSError("External DNS resolution is forbidden by legacy-change-guard")
    error.code = "LCG_NETWORK_BLOCKED"
    raise error


socket.getaddrinfo = guarded_getaddrinfo


def guarded_connect(sock, address):
    host = address[0] if isinstance(address, tuple) and address else None
    if host in {"127.0.0.1", "::1", "localhost"}:
        return original_connect(sock, address)
    error = OSError("Real network requests are forbidden by legacy-change-guard")
    error.code = "LCG_NETWORK_BLOCKED"
    raise error


socket.socket.connect = guarded_connect


class MockResponse(io.BytesIO):
    def __init__(self, body, status=200, headers=None):
        super().__init__(body)
        self.status = status
        self.headers = headers or {}

    def getcode(self):
        return self.status

    def info(self):
        return self.headers


def mocked_urlopen(url, *args, **kwargs):
    target = url.full_url if hasattr(url, "full_url") else str(url)
    routes = json.loads(os.environ.get("LCG_NETWORK_ROUTES", "[]"))
    for route in routes:
        if route.get("url") == target:
            return MockResponse(str(route.get("body", "")).encode("utf-8"), route.get("status", 200), route.get("headers", {}))
    error = OSError("Real network requests are forbidden by legacy-change-guard")
    error.code = "LCG_NETWORK_BLOCKED"
    raise error


urllib.request.urlopen = mocked_urlopen
