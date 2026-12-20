"""Synthetic announcement checks; no external source is contacted."""

import json
from pathlib import Path

import pytest

from app.services.automation.announcement_check import check

CASES = json.loads((Path(__file__).parent / "fixtures" / "announcement_cases.json").read_text())


@pytest.mark.parametrize("sample", CASES, ids=lambda sample: str(sample["case"]))
def test_located_cells_and_refusal_of_missing_conflicting_or_unconfirmed_cases(sample):
    case = sample["case"]
    subject = {"symbol": "000001", "period": "2024", "field": "revenue"}
    cell = {"field": "revenue", "period": "2024", "page": 4, "row": "revenue", "column": "2024", "value": str(100 + case), "currency": "CNY", "unit": "yuan", "scope": "consolidated"}
    document = {"issuer": "Synthetic issuer", "disclosed_at": "2025-04-01T00:00:00+00:00", "version": "v1", "version_confirmed": True, "cells": [cell]}
    documents = [document]
    if 5 <= case < 10:
        documents = []
    elif 10 <= case < 15:
        documents.append({**document, "cells": [{**cell, "scope": "parent"}]})
    elif case >= 15:
        document["version_confirmed"] = False
        documents.append({**document, "version": "v2", "cells": [{**cell, "value": str(200 + case)}]})
    result = check(subject, documents)
    assert result["status"] == sample["expected"]
    if case < 5:
        assert result["reading"] == {"value": cell["value"], "unit": "yuan", "period": "2024"}
    else:
        assert result["reading"] is None
