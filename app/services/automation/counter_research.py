"""Classify supplied evidence without executing document instructions."""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.research.auditor import audit_packets


def audit_numeric_evidence(documents, *, now):
    """Apply the packet auditor's date heuristic to structured numeric cells."""
    items, gaps = [], []
    for document in documents:
        for cell in document.get("numeric_evidence", []):
            item = {key: cell.get(key) for key in ("metric", "value", "unit", "as_of", "source", "location")}
            try:
                value = Decimal(str(item["value"]))
                if not value.is_finite() or any(item[key] in (None, "") for key in item):
                    raise ValueError("incomplete")
                date = datetime.fromisoformat(item["as_of"].replace("Z", "+00:00"))
                if date.tzinfo is None or date > now:
                    raise ValueError("invalid timestamp")
            except (InvalidOperation, KeyError, ValueError, TypeError):
                gaps.append({"id": document.get("id"), "reason": "numeric_evidence_incomplete"})
                continue
            items.append(item)
    if not items:
        return {"items": [], "findings": None, "gaps": gaps, "scope": "no_numeric_evidence"}
    packets = {"market_data": {f"evidence_{index}": {"as_of": item["as_of"], "evidence": item} for index, item in enumerate(items)}}
    findings = audit_packets(packets, today=now.date())
    findings["audited_at"] = now.isoformat()
    return {"items": items, "findings": findings, "gaps": gaps, "scope": "packet_auditor_market_date_heuristic_only"}


def classify(documents, *, now, known_ids=(), known_before=None):
    supports, refutations, gaps = [], [], []
    seen = set(known_ids)
    for document in documents:
        identity = document.get("id")
        try:
            disclosure = datetime.fromisoformat(document["disclosed_at"].replace("Z", "+00:00"))
            if disclosure.tzinfo is None or disclosure > now:
                raise ValueError("invalid disclosure time")
        except (KeyError, ValueError, TypeError):
            gaps.append({"id": identity, "reason": "disclosure_time_unavailable"})
            continue
        if identity in seen or (known_before is not None and disclosure <= known_before):
            classification = "repeated_old_material"
        elif known_before is not None:
            classification = "new_evidence"
        else:
            gaps.append({"id": identity, "reason": "novelty_baseline_missing"})
            continue
        seen.add(identity)
        item = {**document, "classification": classification, "observed_at": now.isoformat()}
        side = document.get("stance")
        if side == "support":
            supports.append(item)
        elif side == "refutation":
            refutations.append(item)
        else:
            gaps.append({"id": identity, "reason": "stance_unconfirmed"})
    if not supports:
        gaps.append({"reason": "support_missing"})
    if not refutations:
        gaps.append({"reason": "refutation_missing"})
    return {"supports": supports, "refutations": refutations, "gaps": gaps,
            "questions_for_user": [], "user_confirm_required": True}
