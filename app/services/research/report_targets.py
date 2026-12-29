"""Match a historical question to a rule that existed before the first disclosure."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.analysis.fundamental.single_quarter import BASIS
from app.storage.database import get_database
from app.storage.research_store import workspace


def _time(raw):
    dt = datetime.fromisoformat(raw)
    if not dt.tzinfo:
        raise ValueError("unknown time zone")
    return dt.astimezone(UTC)


def _number(value):
    return format(value.normalize(), "f")


def _matches(rule, evidence, view):
    """An exact report binding, or a frozen check of the same revision."""
    checked = json.loads(rule["evidence"] or "{}")
    snapshot = json.loads(rule["source_snapshot"] or "{}")
    direct = (
        rule["source_thread_id"] == view["thread_id"]
        and snapshot.get("report_version") == view["version"]
    )
    exact_check = (
        checked.get("source_ref") == evidence["source_ref"]
        and checked.get("metric") == evidence["metric"]
        and checked.get("basis") == rule["basis"]
        and checked.get("unit") == evidence["unit"]
        and (checked.get("raw_fields") or {}).get("scope") == evidence["scope"]
        and checked.get("target_period") == evidence["period"]
        and Decimal(str(checked.get("value"))) == Decimal(str(evidence["value"]))
        and _time(rule["checked_at"]) <= _time(view["observed_at"])
        and not checked.get("conflict")
    )
    if not direct and not exact_check:
        return False
    source = checked if exact_check else evidence
    first = source.get("first_disclosed_at") or source.get("disclosed_at")
    if not first or (source.get("revision_of") and not source.get("first_disclosed_at")):
        return False
    disclosed = _time(first)
    until = _time(rule["effective_to"]) if rule["effective_to"] else None
    start = _time(rule["effective_from"])
    precision = source.get("first_disclosed_at_precision") or source.get("disclosed_at_precision")
    if precision == "date" and start >= disclosed - timedelta(days=1):
        return False
    return start < disclosed <= _time(view["observed_at"]) and (not until or disclosed < until)


def compare_target(view, symbol, evidence, rule_id):
    """Read only the licensed personal workspace and only the selected metric/period."""
    ws = workspace()
    item = view["by_symbol"][symbol]
    unknown = (
        "target_unknown",
        "本报告没有可核验的已确认目标。请在跟踪记录选择目标，上期数值不能代替目标。",
        [],
        [],
    )
    if (
        not ws
        or not evidence
        or item["market"] != "cn"
        or item["audit"] == "blocked"
        or evidence["metric"] != "gross_margin_sq"
        or evidence["unit"] != "ratio"
        or evidence["period_type"] != "quarter"
        or not evidence["period"]
        or evidence["basis"] not in (BASIS, "single-quarter")
        or not evidence["scope"]
        or evidence["quality"] != "verified"
    ):
        return unknown
    with get_database()._get_connection() as conn:
        candidates = conn.execute(
            """
            SELECT r.id,r.version,r.watch_item_id,r.threshold,r.operator,r.basis,
                   r.effective_from,r.effective_to,t.source_thread_id,t.source_snapshot,
                   c.evidence,c.checked_at
            FROM research_rule_versions r
            JOIN research_watch_items w ON w.id=r.watch_item_id AND w.workspace_id=r.workspace_id
            JOIN research_thesis_versions t ON t.id=r.thesis_version_id AND t.workspace_id=r.workspace_id
            LEFT JOIN research_check_results c ON c.workspace_id=r.workspace_id AND c.rule_version_id=r.id
                AND c.target_period=r.target_period AND c.outcome IN ('met','not_met')
            WHERE r.workspace_id=? AND upper(w.market)='CN' AND w.symbol=? AND r.kind='metric'
              AND r.metric=? AND r.unit='ratio' AND r.basis=? AND r.target_period=?
              AND (? IS NULL OR r.id=?)
            ORDER BY r.effective_from DESC,r.id,c.checked_at DESC LIMIT 51""",
            (ws, symbol, evidence["metric"], BASIS, evidence["period"], rule_id, rule_id),
        ).fetchall()
    if len(candidates) > 50:
        return "target_ambiguous", "匹配条件过多，请在跟踪页核对原始条件。", [], []
    found = {}
    for rule in candidates:
        try:
            if not _matches(rule, evidence, view):
                continue
            threshold = Decimal(rule["threshold"])
            if not threshold.is_finite():
                continue
            found[rule["id"]] = dict(
                rule_id=rule["id"],
                watch_id=rule["watch_item_id"],
                version=rule["version"],
                effective_from=rule["effective_from"],
                threshold=rule["threshold"],
                operator=rule["operator"],
                period=evidence["period"],
            )
        except (TypeError, AttributeError, ValueError, InvalidOperation):
            continue
    options = list(found.values())
    if len(options) > 1:
        return "target_ambiguous", "这期有多条已确认的目标，请选择一条比较。", [], options[:10]
    if not options:
        return unknown
    target = options[0]
    actual = Decimal(str(evidence["value"])) * 100
    expected = Decimal(target["threshold"]) * 100
    answer = (
        f"{target['period']} 单季毛利率 {_number(actual)}%，原定目标 {target['operator']} {_number(expected)}%，"
        f"相对目标 {_number(actual - expected)} 个百分点。依据为披露前确认的第 {target['version']} 版条件。"
    )
    return "target_compared", answer, [evidence["ref"]], options
