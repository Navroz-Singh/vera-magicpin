import json
from pathlib import Path

import pytest


@pytest.fixture
def samples():
    return json.loads(Path(__file__).with_name("examples.json").read_text(encoding="utf-8"))
