"""Conservative reading of located, structured announcement cells."""

from decimal import Decimal, InvalidOperation


def _valid(value):
    try:
        return Decimal(str(value)).is_finite()
    except (InvalidOperation, TypeError):
        return False


def check(subject, documents):
    field = subject.get("field")
    period = subject.get("period")
    citations = []
    gaps = []
    for document in documents[:5]:
        for cell in document.get("cells", []):
            if cell.get("field") != field or cell.get("period") != period:
                continue
            citation = {key: document.get(key) for key in ("issuer", "disclosed_at", "version")}
            citation.update(
                {
                    key: cell.get(key)
                    for key in (
                        "period",
                        "page",
                        "row",
                        "column",
                        "value",
                        "currency",
                        "unit",
                        "scope",
                    )
                }
            )
            citations.append(citation)
    if not citations:
        gaps.append("source_or_cell_missing")
    required = (
        "issuer",
        "disclosed_at",
        "version",
        "period",
        "page",
        "row",
        "column",
        "value",
        "currency",
        "unit",
        "scope",
    )
    if any(any(c.get(k) in (None, "") for k in required) for c in citations):
        gaps.append("citation_incomplete")
    if any(not _valid(c.get("value")) for c in citations):
        gaps.append("unsupported_number")
    if any(not d.get("version_confirmed", False) for d in documents):
        gaps.append("version_unconfirmed")
    if (
        len({(c.get("value"), c.get("currency"), c.get("unit"), c.get("scope")) for c in citations})
        > 1
    ):
        gaps.append("conflicting_statement_or_basis")
    if len(citations) > 3:
        gaps.append("citation_limit")
    citations = citations[:3]
    return {
        "status": "needs_review" if gaps else "answered",
        "citations": citations,
        "reading": None
        if gaps
        else {"value": citations[0]["value"], "unit": citations[0]["unit"], "period": period},
        "gaps": gaps,
    }
