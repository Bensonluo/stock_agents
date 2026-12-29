"""Compare frozen, individually visible report observations, with no quote lookup."""

from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, HTTPException, Query

from app.services.research.report_access import can_read, visibility_sql
from app.services.research.report_evidence import frozen_report
from app.storage.database import get_database

router = APIRouter()
METRICS = {
    "gross_margin_sq": "单季毛利率",
    "revenue_growth": "营收增速",
    "debt_ratio": "资产负债率",
    "pe_ratio": "市盈率",
    "pb_ratio": "市净率",
}


def _time(raw):
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw)
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    except (ValueError, TypeError):
        return None


def _side(view, symbol):
    entry = view["by_symbol"].get(symbol)
    if (
        not entry
        or not entry["available"]
        or view["status"] not in ("completed", "partial", "partial_success")
    ):
        return None
    cutoff = view["observed_at"] or entry["as_of"]
    if not _time(cutoff) or not entry["market"]:
        return None
    return dict(
        thread_id=view["thread_id"], at=cutoff, action=entry["action"], market=entry["market"]
    )


def _measure(entry, metric):
    rows = [r for r in entry["evidence"] if r["metric"] == metric and _time(r["as_of"])]
    if not rows:
        return None
    latest = max(rows, key=lambda r: _time(r["as_of"]))
    if any(
        _time(r["as_of"]) == _time(latest["as_of"]) and r["value"] != latest["value"] for r in rows
    ):
        return None
    return {**latest, "currency": latest["currency"] or entry["currency"]}


def difference(a, b, metric):
    if not a or not b:
        return "缺少同项证据", None
    for key, label in (
        ("unit", "单位"),
        ("currency", "币种"),
        ("scope", "合并范围"),
        ("period_type", "期间类型"),
        ("basis", "计算口径"),
        ("formula_version", "公式版本"),
        ("quality", "数据质量"),
    ):
        if a.get(key) != b.get(key):
            return label + "不同", None
        if not a.get(key):
            return label + "未知", None
    if a["quality"] != "verified":
        return "含估算值", None
    if metric == "gross_margin_sq" and a["period_type"] not in (
        "quarter",
        "single_quarter",
        "single",
        "单季",
    ):
        return "不是单季口径", None
    if metric not in ("pe_ratio", "pb_ratio") and not (a["period"] and b["period"]):
        return "报告期未知", None
    same = a["period"] == b["period"] if a["period"] else a["as_of"] == b["as_of"]
    if a["period"] and b["period"] and a["period"] > b["period"]:
        return "报告期倒退", None
    delta = Decimal(str(b["value"])) - Decimal(str(a["value"]))
    if same and not delta:
        return "重复引用同一期数据", None
    if a["unit"] == "ratio":
        delta *= 100
    suffix = {
        "ratio": " 个百分点",
        "percent": " 个百分点",
        "%": " 个百分点",
        "multiple": " 倍",
    }.get(a["unit"])
    if not suffix:
        return "单位未支持", None
    change = "同一期修订" if same else "新报告期" if b["period"] else "新观察日"
    return change, format(delta.normalize(), "+f") + suffix


@router.get("/reports/compare")
def compare(to: str, symbol: str, previous: str | None = Query(default=None, alias="from")):
    current = frozen_report(to)
    right = _side(current, symbol)
    empty = dict(before=None, after=right, options=[], rows=[], truncated=False)
    if not right:
        return {**empty, "reason": "当前归档缺少可确认的标的、市场或时点。"}
    db = get_database()
    with db._get_connection() as conn:
        visibility, params = visibility_sql(conn)
        records = conn.execute(
            f"""
            SELECT thread_id FROM analysis_history
            WHERE thread_id!=? AND status IN ('completed','partial','partial_success')
              AND {visibility}
              AND EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid(symbols) THEN symbols ELSE '[]' END)
                          WHERE value=?)
            ORDER BY created_at DESC, id DESC LIMIT 201
        """,
            (to, *params, symbol),
        ).fetchall()
    candidates = {}
    ids = [row[0] for row in records[:200]]
    if previous and previous not in ids:
        ids.append(previous)
    for thread_id in ids:
        if not can_read(thread_id):
            continue
        view = frozen_report(thread_id)
        left = _side(view, symbol)
        if left and left["market"] == right["market"] and _time(left["at"]) < _time(right["at"]):
            candidates[thread_id] = (left, view["by_symbol"][symbol])
    if previous and previous not in candidates:
        raise HTTPException(404, "找不到可对照的较早归档")
    options = sorted(
        (item[0] for item in candidates.values()), key=lambda row: _time(row["at"]), reverse=True
    )
    if not options:
        return {
            **empty,
            "reason": "还没有更早的同市场报告，可继续阅读本次研究。",
            "truncated": len(records) > 200,
        }
    before, old = candidates[previous or options[0]["thread_id"]]
    new = current["by_symbol"][symbol]
    rows = []
    for metric, name in METRICS.items():
        a, b = _measure(old, metric), _measure(new, metric)
        if not (a or b):
            continue
        change, delta = difference(a, b, metric)
        if "blocked" in (old["audit"], new["audit"]):
            change, delta = "证据审计阻断", None
        rows.append(dict(name=name, before=a, after=b, change=change, difference=delta))
    rows.sort(key=lambda r: r["difference"] is None)
    return dict(
        before=before,
        after=right,
        rows=rows,
        options=options,
        truncated=len(records) > 200,
        reason=None if rows else "两份归档都没有可核对的同口径指标。",
    )
