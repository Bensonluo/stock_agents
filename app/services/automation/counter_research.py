"""Classify supplied evidence without executing document instructions."""

import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.research.auditor import audit_packets


def audit_numeric_evidence(documents, *, now):
    """Apply the packet auditor's date heuristic to structured numeric cells."""
    items, gaps = [], []
    for document in documents:
        for cell in document.get("numeric_evidence", []):
            item = {
                key: cell.get(key)
                for key in ("metric", "value", "unit", "as_of", "source", "location")
            }
            try:
                value = Decimal(str(item["value"]))
                if not value.is_finite() or any(item[key] in (None, "") for key in item):
                    raise ValueError("incomplete")
                date = datetime.fromisoformat(item["as_of"].replace("Z", "+00:00"))
                if date.tzinfo is None or date > now:
                    raise ValueError("invalid timestamp")
            except (InvalidOperation, KeyError, ValueError, TypeError, AttributeError):
                gaps.append({"id": document.get("id"), "reason": "numeric_evidence_incomplete"})
                continue
            items.append(item)
    if not items:
        return {"items": [], "findings": None, "gaps": gaps, "scope": "no_numeric_evidence"}
    packets = {
        "market_data": {
            f"evidence_{index}": {"as_of": item["as_of"], "evidence": item}
            for index, item in enumerate(items)
        }
    }
    findings = audit_packets(packets, today=now.date())
    findings["audited_at"] = now.isoformat()
    return {
        "items": items,
        "findings": findings,
        "gaps": gaps,
        "scope": "packet_auditor_market_date_heuristic_only",
    }


def visible(document, now):
    try:
        disclosed = datetime.fromisoformat(document["disclosed_at"].replace("Z", "+00:00"))
        obtained = datetime.fromisoformat(
            document.get("obtained_at", document["disclosed_at"]).replace("Z", "+00:00")
        )
        return disclosed if disclosed <= now and obtained <= now else None
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def numbers(text):
    return set(re.findall(r"[-+]?\d+(?:\.\d+)?%?", text))


def classify(documents, *, now, known_ids=(), known_before=None, symbol=None):
    supports, refutations, neutral, gaps = [], [], [], []
    seen = set()
    for document in documents:
        identity = document.get("id")
        disclosure = visible(document, now)
        if not disclosure:
            gaps.append({"id": identity, "reason": "disclosure_time_unavailable"})
            continue
        if symbol and document.get("symbol") != symbol:
            gaps.append({"id": identity, "reason": "symbol_mismatch"})
            continue
        if (
            not identity
            or not isinstance(document.get("text"), str)
            or not document["text"].strip()
        ):
            gaps.append({"id": identity, "reason": "citation_incomplete"})
            continue
        key = (document.get("source_ref") or identity, document.get("version"))
        if key in seen:
            continue
        seen.add(key)
        if identity in known_ids or (known_before is not None and disclosure <= known_before):
            classification = "repeated_old_material"
        elif known_before is not None:
            classification = "new_evidence"
        else:
            gaps.append({"id": identity, "reason": "novelty_baseline_missing"})
            continue
        audit = audit_numeric_evidence([document], now=now)
        backed = {
            str(cell["value"]) + ("%" if cell["unit"] == "%" else "") for cell in audit["items"]
        }
        gaps.extend(audit["gaps"])
        if numbers(document["text"]) - backed:
            gaps.append({"id": identity, "reason": "unsupported_number"})
            continue
        item = {
            **document,
            "numeric_evidence": audit["items"],
            "classification": classification,
            "observed_at": now.isoformat(),
        }
        side = document.get("stance")
        if side == "support":
            supports.append(item)
        elif side == "refutation":
            refutations.append(item)
        else:
            neutral.append(item)
            gaps.append({"id": identity, "reason": "stance_unconfirmed"})
    if not supports:
        gaps.append({"reason": "support_missing"})
    if not refutations:
        gaps.append({"reason": "refutation_missing"})
    return {
        "supports": supports,
        "refutations": refutations,
        "neutral": neutral,
        "gaps": gaps,
        "questions_for_user": ["请补充可定位的公告原文，或设定人工复查日期。"] if gaps else [],
        "user_confirm_required": True,
    }
