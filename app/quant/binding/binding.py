"""Atomic account and mandate creation for a confirmed preview."""

import base64
import json
import zipfile
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import HTTPException

from app.quant.binding.preview import RULES, create_preview, effective_day
from app.quant.execution.ledger_migrations import migrate_paper_bindings
from app.quant.execution.mandate import PaperMandate
from app.quant.plans.experiments import get_experiment
from app.quant.plans.service import get_plan
from app.services.research.events import record_event
from app.storage.research_store import encode


def bind(conn, ledger, ws, body, now: datetime):
    with ledger._connect() as book:
        migrate_paper_bindings(book)
        book.execute("BEGIN IMMEDIATE")
        existing = book.execute("SELECT request_json,payload_json FROM quant_paper_bindings WHERE workspace_id=? AND request_key=?", (ws, body["idempotency_key"])).fetchone()
        if existing:
            if existing[0] != encode(body):
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            return json.loads(existing[1])
        row = conn.execute("SELECT payload_json FROM quant_paper_previews WHERE workspace_id=? AND id=?", (ws, body["preview_id"])).fetchone()
        if not row:
            raise HTTPException(404, detail={"code": "not_found"})
        preview = json.loads(row[0])
        prior = book.execute(
            "SELECT request_json,payload_json FROM quant_paper_bindings "
            "WHERE workspace_id=? AND json_extract(request_json, '$.preview_id')=? LIMIT 1",
            (ws, body["preview_id"]),
        ).fetchone()
        if prior:
            if json.loads(prior[0])["confirmed"] != body["confirmed"]:
                raise HTTPException(409, detail={"code": "preview_already_bound"})
            return json.loads(prior[1])
        plan = get_plan(conn, ws, preview["plan"]["id"])
        # A preview can span local midnight without reaching its 30 minute TTL.
        # The cycle cannot trade an opening on the confirmation date itself.
        market = preview["account_template"]["market"]
        day_changed = (
            market in ("cn", "us")
            and effective_day(market, None, now)[0] != preview["first_effective_trading_day"]
        )
        if (datetime.fromisoformat(preview["expires_at"]) <= now or not plan
                or plan["current_version"] != preview["observed_current_version"] or day_changed):
            latest = None
            if plan and plan["versions"][-1]["experiment_id"]:
                latest = create_preview(conn, ws, {
                    "plan_id": plan["id"], "plan_version": plan["current_version"],
                    "account_template": preview["account_template"],
                    "idempotency_key": f"refresh-{uuid4().hex}",
                }, now)
            raise HTTPException(409, detail={"code": "preview_stale", "latest": latest})
        newer = conn.execute(
            "SELECT payload_json FROM quant_paper_previews WHERE workspace_id=? AND rowid > "
            "(SELECT rowid FROM quant_paper_previews WHERE workspace_id=? AND id=?) ORDER BY rowid DESC",
            (ws, ws, body["preview_id"]),
        ).fetchall()
        for candidate in newer:
            latest = json.loads(candidate[0])
            if (latest["plan"]["id"] == preview["plan"]["id"] and
                    latest["account_template"] != preview["account_template"]):
                raise HTTPException(409, detail={"code": "preview_stale", "latest": latest})
        version = next((v for v in plan["versions"] if v["version"] == preview["plan"]["version"]), None)
        source = get_experiment(conn, ws, version["experiment_id"]) if version and version["experiment_id"] else None
        recompute_id = preview["recompute"]["account_conditions"]["experiment_id"]
        recompute = get_experiment(conn, ws, recompute_id) if recompute_id else None
        if (not source or version["params"] != preview["plan"]["params"] or
                source["id"] != preview.get("source_experiment_id") or not recompute or
                (recompute.get("inputs") or {}).get("panel_fingerprint") != preview["input_fingerprint"] or
                (source.get("inputs") or {}).get("panel_fingerprint") != preview["input_fingerprint"]):
            raise HTTPException(409, detail={"code": "preview_stale", "latest": preview})
        from app.quant.backtest.walkforward_repro import read_panel_archive
        from app.quant.backtest.walkforward_snapshot import panel_fingerprint

        archive = source["inputs"].get("archive")
        try:
            panel, _ = read_panel_archive(base64.b64decode(archive["base64"], validate=True))
            if panel_fingerprint(panel) != preview["input_fingerprint"]:
                raise ValueError("input fingerprint changed")
        except (ValueError, KeyError, TypeError, OSError, zipfile.BadZipFile):
            raise HTTPException(409, detail={"code": "preview_stale", "latest": preview}) from None
        confirmation = body["confirmed"]
        if (confirmation["plan_version"] != preview["plan"]["version"] or
                confirmation["recompute_experiment_id"] != preview["recompute"]["account_conditions"]["experiment_id"]):
            raise HTTPException(409, detail={"code": "preview_stale", "latest": preview})
        if (preview["first_effective_trading_day"] is None and
                confirmation.get("first_effective_day_unknown") != "由下一次例行调仓决定"):
            raise HTTPException(409, detail={"code": "exception_policy_unconfirmed"})
        if preview["recompute"]["blocking"]:
            raise HTTPException(409, detail={"code": "preview_blocked", "blocking": preview["recompute"]["blocking"]})
        from app.api.routes.quant import QuantBacktestRequest

        params = QuantBacktestRequest.model_validate(preview["plan"]["params"]).model_dump()
        if params.get("factor_rule") or params.get("sectors"):
            raise HTTPException(409, detail={"code": "unsupported_parameter"})
        fields = set(PaperMandate.__dataclass_fields__)
        mandate = PaperMandate.from_dict({**{k: v for k, v in params.items() if k in fields},
                                          **{k: value for k, (_, value, _) in RULES.items()}})
        stamp = now.astimezone(UTC).isoformat()
        account_id, binding_id = uuid4().hex, uuid4().hex
        template = preview["account_template"]
        cash = template["initial_cash"]
        book.execute("INSERT INTO quant_accounts VALUES (?,?,?,?,?,?,0,?,?)", (account_id, template["name"], template["market"], cash, cash, cash, stamp, stamp))
        book.execute("INSERT INTO quant_account_mandates (account_id,enabled,config_json,created_at,updated_at,pending_build) VALUES (?,?,?,?,?,0)", (account_id, int(mandate.enabled), encode(mandate.to_dict()), stamp, stamp))
        binding = {"id": binding_id, "account_id": account_id, "plan_id": plan["id"], "plan_version": preview["plan"]["version"], "preview_id": preview["preview_id"], "status": "active", "version": 1, "created_at": stamp}
        binding["exception_policy"] = confirmation.get("first_effective_day_unknown")
        binding["request_id"] = body["idempotency_key"]
        binding["plan_name"] = plan["name"]
        binding["first_effective_trading_day"] = preview["first_effective_trading_day"]
        binding["differences"] = preview["differences"]
        binding["recompute_experiment_id"] = confirmation["recompute_experiment_id"]
        result = {"binding": binding, "account": {"account_id": account_id, **template}}
        book.execute("INSERT INTO quant_paper_bindings VALUES (?,?,?,?,?,?,1)", (binding_id, ws, account_id, body["idempotency_key"], encode(body), encode(result)))
        return result


def reconcile_event(conn, ws, result, now):
    binding = result["binding"]
    found = conn.execute(
        "SELECT 1 FROM research_events WHERE workspace_id=? AND kind='paper_bound' AND source=?",
        (ws, binding["request_id"]),
    ).fetchone()
    if not found:
        record_event(conn, ws, "paper_bound", binding["id"], binding["request_id"], now)


def list_bindings(ledger, ws, binding_id=None, account_id=None):
    with ledger._connect() as book:
        migrate_paper_bindings(book)
        rows = book.execute("SELECT payload_json FROM quant_paper_bindings WHERE workspace_id=? AND (? IS NULL OR id=?) AND (? IS NULL OR account_id=?)", (ws, binding_id, binding_id, account_id, account_id)).fetchall()
        return [json.loads(row[0]) for row in rows]


def set_paused(ledger, ws, binding_id, expected_version, paused, key, now):
    with ledger._connect() as book:
        migrate_paper_bindings(book)
        book.execute("BEGIN IMMEDIATE")
        request = encode({"binding_id": binding_id, "expected_version": expected_version, "paused": paused})
        prior = book.execute(
            "SELECT request_json,response_json FROM quant_paper_binding_requests WHERE workspace_id=? AND request_key=?",
            (ws, key),
        ).fetchone()
        if prior:
            if prior[0] != request:
                raise HTTPException(409, detail={"code": "idempotency_key_reused"})
            return json.loads(prior[1])
        row = book.execute("SELECT payload_json,version,account_id FROM quant_paper_bindings WHERE workspace_id=? AND id=?", (ws, binding_id)).fetchone()
        if not row:
            raise HTTPException(404, detail={"code": "not_found"})
        result = json.loads(row[0])
        if row[1] != expected_version:
            raise HTTPException(409, detail={"code": "version_conflict", "latest": result})
        result["binding"]["version"] += 1
        result["binding"]["status"] = "paused" if paused else "active"
        mandate = book.execute("SELECT config_json FROM quant_account_mandates WHERE account_id=?", (row[2],)).fetchone()
        config = json.loads(mandate[0])
        config["enabled"] = not paused
        book.execute("UPDATE quant_account_mandates SET enabled=?,config_json=?,updated_at=? WHERE account_id=?", (int(not paused), encode(config), now.astimezone(UTC).isoformat(), row[2]))
        book.execute("UPDATE quant_paper_bindings SET payload_json=?,version=? WHERE workspace_id=? AND id=?", (encode(result), result["binding"]["version"], ws, binding_id))
        book.execute(
            "INSERT INTO quant_paper_binding_requests VALUES (?,?,?,?)",
            (ws, key, request, encode(result)),
        )
        return result
