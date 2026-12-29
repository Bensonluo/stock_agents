"""Budgeted, resumable automation with per-step evidence checkpoints."""

import json
import queue
import threading
import time
from datetime import UTC, datetime

from app.services.automation.announcement_check import check
from app.services.automation.counter_research import (
    audit_numeric_evidence,
    classify,
    numbers,
    visible,
)
from app.utils.llm_language import OUTPUT_LANGUAGE_RULE

LIMITS = {"documents": 5, "model_calls": 3, "elapsed_seconds": 120}


class StopRunError(Exception):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Context:
    def __init__(self, run, store, model, clock, cancel_flag):
        self.run, self.store, self.model, self.clock, self.cancel_flag = (
            run,
            store,
            model,
            clock,
            cancel_flag,
        )
        self.start = clock()
        self.cutoff = (
            datetime.fromisoformat(run["created_at"]) if run.get("created_at") else self.start
        )
        self.deadline = time.monotonic() + max(
            0, run["budget"]["elapsed_seconds"] - run["used"]["elapsed_seconds"]
        )

    def call(self, function):
        results = queue.Queue(maxsize=1)

        def invoke():
            try:
                results.put((True, function()))
            except Exception as exc:
                results.put((False, exc))

        threading.Thread(target=invoke, daemon=True).start()
        while True:
            self.guard()
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise StopRunError("timeout")
            try:
                success, value = results.get(timeout=min(remaining, 0.05))
            except queue.Empty:
                continue
            if not success:
                raise value
            return value

    def guard(self):
        if self.cancel_flag():
            raise StopRunError("cancelled")
        elapsed = (self.clock() - self.start).total_seconds()
        if (
            elapsed + self.run["used"]["elapsed_seconds"] >= self.run["budget"]["elapsed_seconds"]
            or time.monotonic() >= self.deadline
        ):
            raise StopRunError("timeout")

    def complete(self, system, user):
        self.guard()
        used, budget = self.run["used"], self.run["budget"]
        if used["model_calls"] >= budget["model_calls"]:
            raise StopRunError("model_budget")
        used["model_calls"] += 1
        self.store.save(self.run)
        answer = self.call(lambda: self.model.complete(system, user))
        self.guard()
        return answer

    def documents(self, fetch):
        self.guard()
        remaining = self.run["budget"]["documents"] - self.run["used"]["documents"]
        if remaining <= 0:
            raise StopRunError("document_budget")
        response = self.call(fetch)
        docs = response.documents[:remaining]
        self.run["used"]["documents"] += len(docs)
        self.store.save(self.run)
        return {"documents": docs, "status": response.status, "reason": response.reason}


def execute(run, *, steps, model, clock, cancel_flag, store):
    """Run named steps, resuming from saved evidence and retaining partial work."""
    run["budget"] = {
        key: min(LIMITS[key], run.get("budget", {}).get(key, value))
        for key, value in LIMITS.items()
    }
    run.setdefault("used", {"documents": 0, "model_calls": 0, "elapsed_seconds": 0})
    if run.get("kind") == "strategy_experiment":
        run["budget"]["elapsed_seconds"] = min(
            run["budget"]["elapsed_seconds"], run["subject"]["plan"]["budget"]["seconds"]
        )
        run["budget"]["param_sets"] = run["subject"]["plan"]["budget"]["param_sets"]
        run["budget"]["parallel"] = run["subject"]["plan"]["budget"]["parallel"]
        run["used"].setdefault("param_sets", 0)
        run["used"].setdefault("parallel_reached", 0)
    context = Context(run, store, model, clock, cancel_flag)
    run["started_at"] = context.start.astimezone(UTC).isoformat()
    run["status"] = "running"
    store.save(run)
    evidence = store.evidence(run["id"])
    pending = [name for name, _ in steps if name not in evidence]
    reason = None
    try:
        for name, step in steps:
            if name in evidence:
                continue
            context.guard()
            value = step(context, evidence)
            # Keep completed input checkpoints, but never publish a late verdict.
            if name == "output":
                context.guard()
            else:
                store.put_evidence(run["id"], name, value)
            evidence[name] = value
            pending.remove(name)
            context.guard()
    except StopRunError as exc:
        reason = exc.reason
    except TimeoutError:
        reason = "timeout"
    except Exception as exc:
        reason = str(exc) or "step_failed"
    finished = clock()
    run["used"]["elapsed_seconds"] = min(
        run["budget"]["elapsed_seconds"],
        run["used"]["elapsed_seconds"] + max(0, (finished - context.start).total_seconds()),
    )
    run["status"] = {"cancelled": "cancelled", "timeout": "timed_out"}.get(
        reason, "failed" if reason else "completed"
    )
    run["stop_reason"] = reason
    run["finished_at"] = finished.astimezone(UTC).isoformat()
    if reason and "output" in evidence:
        evidence.pop("output")
        pending.append("output")
    run["result"] = {**(evidence.get("output") or {}), "missing": pending}
    if run.get("kind") == "strategy_experiment":
        if "output" not in evidence:
            run["result"].update(
                {
                    "isolated": True,
                    "candidates": [
                        evidence[key] for key in evidence if key.startswith("candidate:")
                    ],
                }
            )
        elif (
            isinstance(run["result"].get("held_out"), dict)
            and run["result"]["held_out"].get("status") != "ok"
        ):
            run["result"]["missing"].append("held_out")
        from app.services.automation.strategy_experiment import persist_result

        try:
            run["result"]["experiment_id"] = persist_result(
                store.workspace_id, run["subject"], run["result"], finished
            )
        except Exception:
            run["status"] = "failed"
            run["stop_reason"] = "experiment_store_failed"
    store.save(run)
    if run["status"] == "completed" and "output" in evidence:
        store.put_evidence(run["id"], "output", evidence["output"])
    return run


def announcement_steps(subject, provider):
    def fetch(ctx, evidence):
        return ctx.documents(lambda: provider.fetch(subject["symbol"], subject["period"]))

    def output(ctx, evidence):
        source = evidence["fetch"]
        unique = {}
        excluded = False
        for doc in source["documents"]:
            if not visible(doc, ctx.cutoff) or doc.get("symbol") != subject["symbol"]:
                excluded = True
                continue
            # Collapse exact duplicates only. Conflicting cells must still be investigated.
            unique[json.dumps(doc, sort_keys=True)] = doc
        result = check(subject, list(unique.values()))
        if excluded:
            result["gaps"].append("disclosure_or_issuer_unverified")
        if source["reason"]:
            result["gaps"].append(source["reason"])
        if result["gaps"]:
            result.update(status="needs_review", reading=None)
        return result

    return [("fetch", fetch), ("output", output)]


def counter_steps(subject, provider, load_thesis):
    def claims(ctx, evidence):
        thesis = load_thesis(subject["thesis_id"])
        prompt = (
            "Split the following user thesis into checkable claims. Return a JSON array of strings. "
            + OUTPUT_LANGUAGE_RULE
        )
        answer = ctx.complete(prompt, json.dumps({"thesis": thesis}, ensure_ascii=False))
        try:
            claims = json.loads(answer)
        except (TypeError, ValueError) as exc:
            raise ValueError("invalid_claims") from exc
        if (
            not isinstance(claims, list)
            or not claims
            or not all(isinstance(c, str) and c for c in claims)
        ):
            raise ValueError("invalid_claims")
        valid = list(
            dict.fromkeys(
                c.strip()
                for c in claims
                if c.strip() and len(c) <= 500 and not numbers(c) - numbers(thesis["statement"])
            )
        )[:5]
        if not valid:
            raise ValueError("invalid_claims")
        return {"thesis": thesis, "claims": valid, "excluded": len(claims) - len(valid)}

    def fetch(ctx, evidence):
        items, reasons = [], []
        before = ctx.cutoff
        for index, claim in enumerate(evidence["claims"]["claims"]):
            key = f"material:{index}"
            response = ctx.store.evidence(ctx.run["id"]).get(key)
            if response is None:
                if ctx.run["used"]["documents"] >= ctx.run["budget"]["documents"] and items:
                    reasons.append("document_budget")
                    break
                response = ctx.documents(lambda: provider.search(claim, before=before))
                ctx.store.put_evidence(ctx.run["id"], key, response)
            for doc in response["documents"]:
                if "claims" in doc and claim not in doc["claims"]:
                    reasons.append("irrelevant_material")
                    continue
                items.append(doc)
            if response["reason"]:
                reasons.append(response["reason"])
        return {"documents": items, "reasons": reasons}

    def output(ctx, evidence):
        baseline = evidence["claims"]["thesis"].get("created_at")
        known_before = datetime.fromisoformat(baseline) if baseline else None
        result = classify(
            evidence["fetch"]["documents"],
            now=ctx.cutoff,
            known_ids=subject.get("known_ids", []),
            known_before=known_before,
            symbol=evidence["claims"]["thesis"].get("symbol") or subject.get("symbol"),
        )
        if evidence["claims"].get("excluded"):
            result["gaps"].append({"reason": "invalid_claims"})
        result["gaps"].extend({"reason": reason} for reason in evidence["fetch"]["reasons"])
        result["numeric_evidence_audit"] = audit_numeric_evidence(
            result["supports"] + result["refutations"] + result["neutral"], now=ctx.cutoff
        )
        return result

    return [("claims", claims), ("fetch", fetch), ("output", output)]
