"""Ridade reegel: sama fixture jookseb TS-poolel (lineRows.test.ts)."""
import json
import os

import pytest

from server.line_rows import rows_of

_FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "line_rows_cases.json")
with open(_FIXTURE, encoding="utf-8") as _f:
    CASES = json.load(_f)


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_fixture_juhtumid(case):
    assert rows_of(case["text"]) == case["rows"]
