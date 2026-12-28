from __future__ import annotations

import asyncio
import datetime as dt
import decimal
import random
import time
import urllib.request
from pathlib import Path


def add(a, b):
    print(f"add:{a}:{b}")
    return a + b


async def async_add(a, b):
    return add(a, b)


class Counter:
    def __init__(self, start=0):
        self.value = start

    def add(self, amount):
        self.value += amount
        return self.value

    async def add_async(self, amount):
        return self.add(amount)


def rejected():
    error = ValueError("rejected by fixture")
    error.code = "E_FIXTURE_REJECT"
    error.details = {"retryable": False}
    raise error


def special_values():
    value = {
        "nan": float("nan"),
        "infinity": float("inf"),
        "negative_zero": -0.0,
        "bigint": 12345678901234567890,
        "decimal": decimal.Decimal("19.995"),
        "datetime": dt.datetime(2025, 1, 1),
        "tuple": (1, 2),
        "set": {2, 1},
        "bytes": b"\x00\xff",
    }
    value["self"] = value
    return value


def write_declared_file():
    Path("result.txt").write_text(f"time:{int(time.time())};random:{random.random()}\n", encoding="utf-8")
    return "written"


async def never():
    await asyncio.Event().wait()


def fetch_external():
    with urllib.request.urlopen("https://external.test/never-allowed") as response:
        return response.read()
