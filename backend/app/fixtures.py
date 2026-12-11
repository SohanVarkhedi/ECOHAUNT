"""Fallback to contract fixtures while the real implementation is not ready.

Every endpoint calls real() first; NotImplementedError or a missing DB falls back to the fixture.
Delete the fallback for an endpoint once its real version is merged and tested.
"""
import json
from .config import FIXTURES


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


def real_or_fixture(fn, name: str, *args, **kw):
    try:
        return fn(*args, **kw)
    except (NotImplementedError, FileNotFoundError):
        return fixture(name)
