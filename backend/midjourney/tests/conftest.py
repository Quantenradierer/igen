import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
CHANNEL = "1576637600767418569"


def load_session(name: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / f"{name}.jsonl").read_text().splitlines()]


@pytest.fixture
def session1():
    return load_session("session1")


@pytest.fixture
def session2():
    return load_session("session2")
