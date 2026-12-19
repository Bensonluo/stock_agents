"""The legacy backtest route rebuilds its response through ``BacktestResponse``, and a
pydantic model keeps only the fields it names: a key the service starts to state and the
model does not is dropped there without a word. Iteration 67 added the drawdown episodes
to the service, saw the service tests pass, and the page stayed empty. This holds every
key of the service's result to the model, naming the ones kept off the wire on purpose.
"""

from __future__ import annotations

import ast
from pathlib import Path

from app.api.routes.backtest import BacktestResponse
from app.services import backtest_service

# Keys the service returns that the route does not restate under their own name: the
# first three come from the request, `trades_list` is sent as `trades`, and the last two
# are counts the page has never been given.
NOT_ON_THE_WIRE = frozenset({"symbol", "strategy", "initial_cash", "trades_list"})
# Keys the route sends under another name: service key -> field on the wire.
RENAMED = {"trades_list": "trades"}


def _service_result_keys() -> set[str]:
    source = Path(backtest_service.__file__ or "").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "run_backtest":
            returns = [n for n in ast.walk(node) if isinstance(n, ast.Return)]
            assert len(returns) == 1
            result = returns[0].value
            assert isinstance(result, ast.Dict)
            return {k.value for k in result.keys if isinstance(k, ast.Constant)}
    raise AssertionError("BacktestService.run_backtest not found")


def test_every_key_the_service_states_is_on_the_wire_or_named_as_off_it() -> None:
    stated = _service_result_keys()
    fields = set(BacktestResponse.model_fields)

    missing_renamed = set(RENAMED.values()) - fields
    assert (
        not missing_renamed
    ), f"the route no longer names the fields it sends the renamed keys as: {sorted(missing_renamed)}"
    dropped = stated - fields - NOT_ON_THE_WIRE
    assert not dropped, (
        f"the service states {sorted(dropped)}, and BacktestResponse drops them: "
        "name the field on the model, or add the key to NOT_ON_THE_WIRE"
    )

    stale = NOT_ON_THE_WIRE - stated
    assert not stale, f"NOT_ON_THE_WIRE names keys the service no longer states: {sorted(stale)}"
