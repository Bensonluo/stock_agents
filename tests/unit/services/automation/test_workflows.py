import json
from datetime import UTC, datetime
from pathlib import Path

from app.services.automation.materials import FixedSampleMaterialsProvider
from app.services.automation.model_port import ScriptedModel
from app.services.automation.runner import counter_steps, execute
from tests.unit.services.automation.test_runner import Store, new_run


def test_counter_workflow_preserves_thesis_and_labels_support_and_refutation():
    docs = json.loads((Path(__file__).parent / "fixtures" / "counter_materials.json").read_text())
    thesis = {"statement": "Profit grows", "created_at": "2023-06-01T00:00:00+00:00"}
    store = Store()
    result = execute(new_run(), steps=counter_steps({"thesis_id": "t"}, FixedSampleMaterialsProvider(docs), lambda _: thesis), model=ScriptedModel(['["profit grows"]']), clock=lambda: datetime(2024, 2, 1, tzinfo=UTC), cancel_flag=lambda: False, store=store)
    assert result["status"] == "completed"
    assert result["result"]["supports"][0]["classification"] == "repeated_old_material"
    assert result["result"]["refutations"][0]["classification"] == "new_evidence"
    assert result["result"]["user_confirm_required"] is True
    assert result["result"]["numeric_evidence_audit"]["findings"]["stale"]
    assert result["result"]["numeric_evidence_audit"]["items"][0]["value"] == "123.4"
    assert store.records["claims"]["thesis"] == thesis
