"""Every way in to the keyed choke points asks the back-off before it gets there.

A choke point asks the provider back-off with ``probe=False``: it follows a
pause and never starts the probe. That is right only while every path to it
has asked once before, with the default, where the path starts. A path that
reaches a choke point without such an entry is held for good after one pause:
nothing it does on its own lets the leg answer again. These tests fail when a
function reaches a choke point without being registered under the entry that
gates it, and when a choke point asks with a right to the probe. Pure static:
the source is read, nothing is imported or run.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.unit.tools.keyed_provider_support import AV_LEG, FINNHUB_LEG

_APP_DIR = Path(__file__).resolve().parents[3] / "app"

# The choke points and the leg each one asks the back-off for.
CHOKE_POINTS = {"_alphavantage_get": AV_LEG, "_finnhub_get": FINNHUB_LEG}
# The names a gate may ask the back-off for a leg under.
LEG_NAMES = {AV_LEG: {"_AV_LEG"}, FINNHUB_LEG: {"FINNHUB_LEG"}}

# The functions that make a request, and the leg each one belongs to.
REQUEST_MAKERS = {
    "_alphavantage_fetch": AV_LEG,
    "_alphavantage_historical": AV_LEG,
    "_finnhub_fetch": FINNHUB_LEG,
    "fetch_us_news": FINNHUB_LEG,
    "_finnhub_historical": FINNHUB_LEG,
    "_sync_fetch_us_raw": FINNHUB_LEG,
}

# A request maker without a gate of its own, and the functions that may reach
# it. Each of them asks the back-off with the default before the request.
REACHED_THROUGH = {
    "_alphavantage_fetch": {"fetch_stock_data"},
    "_alphavantage_historical": {"fetch_historical"},
    "_finnhub_fetch": {"fetch_stock_data"},
    "_finnhub_historical": {"fetch_historical"},
}
# The request makers that gate themselves: the entry is the same function.
GATED_THEMSELVES = {"fetch_us_news", "_sync_fetch_us_raw"}

_WATCHED = set(CHOKE_POINTS) | set(REQUEST_MAKERS) | {"provider_leg_open"}


@dataclass(frozen=True)
class _Function:
    """A function or method of the application, by what it names."""

    where: str
    name: str
    names: set[str]
    calls: set[str]
    # Per leg: the looks that may start a probe, and those that may not.
    entry_gates: dict[str, int]
    inner_looks: dict[str, int]


def _scopes(source: str) -> Iterator[tuple[str, ast.AST]]:
    """(name, node) of every function and method of a module. A nested
    function counts as part of the one it sits in, as a caller sees it."""
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            yield node.name, node
        elif isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                    yield f"{node.name}.{item.name}", item


def _asks(node: ast.AST, leg: str) -> bool:
    """A call of ``provider_leg_open`` for ``leg``."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
        return False
    if node.func.id != "provider_leg_open" or not node.args:
        return False
    asked_for = node.args[0]
    return isinstance(asked_for, ast.Name) and asked_for.id in LEG_NAMES[leg]


def _is_inner_look(node: ast.Call) -> bool:
    """A gate call that passes ``probe=False``."""
    return any(
        keyword.arg == "probe"
        and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False
        for keyword in node.keywords
    )


def _looks(node: ast.AST, leg: str) -> tuple[int, int]:
    """(entry gates, inner looks) a function holds for ``leg``."""
    calls = [child for child in ast.walk(node) if _asks(child, leg)]
    inner = sum(1 for call in calls if _is_inner_look(call))
    return len(calls) - inner, inner


def _functions_under(app_dir: Path) -> list[_Function]:
    """Every function under ``app_dir`` that names one of the watched names."""
    found: list[_Function] = []
    for path in sorted(app_dir.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        if not any(name in source for name in _WATCHED):
            continue
        module = path.relative_to(app_dir).with_suffix("").as_posix()
        for name, node in _scopes(source):
            names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
            if not names & _WATCHED:
                continue
            calls = {
                child.func.id
                for child in ast.walk(node)
                if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
            }
            looks = {leg: _looks(node, leg) for leg in LEG_NAMES}
            found.append(
                _Function(
                    where=f"{module}:{name}",
                    name=name,
                    names=names,
                    calls=calls,
                    entry_gates={leg: pair[0] for leg, pair in looks.items()},
                    inner_looks={leg: pair[1] for leg, pair in looks.items()},
                )
            )
    return found


def _ways_in(app_dir: Path, maker: str) -> list[_Function]:
    """The functions that reach a request maker: they name it and are not it."""
    return [f for f in _functions_under(app_dir) if maker in f.names and f.name != maker]


def _ungated(app_dir: Path, maker: str) -> list[str]:
    """The ways in to a request maker that ask the back-off with no right to
    start the probe, or not at all."""
    leg = REQUEST_MAKERS[maker]
    return sorted(f.where for f in _ways_in(app_dir, maker) if f.entry_gates[leg] == 0)


class TestEveryWayInAsksFirst:
    def test_the_request_makers_are_the_registered_ones(self) -> None:
        """A function that calls a choke point is known; a known one calls it."""
        callers = [f for f in _functions_under(_APP_DIR) if f.calls & set(CHOKE_POINTS)]

        assert {f.name for f in callers} == set(REQUEST_MAKERS)

    @pytest.mark.parametrize("choke", sorted(CHOKE_POINTS))
    def test_a_choke_point_asks_with_the_inner_look_only(self, choke: str) -> None:
        """It follows the pause, and leaves the probe to the entry."""
        leg = CHOKE_POINTS[choke]
        found = [f for f in _functions_under(_APP_DIR) if f.name == choke]

        assert len(found) == 1
        assert found[0].inner_looks[leg] >= 1 and found[0].entry_gates[leg] == 0

    @pytest.mark.parametrize("maker", sorted(REACHED_THROUGH))
    def test_a_request_maker_is_reached_only_through_its_entries(self, maker: str) -> None:
        assert {f.name for f in _ways_in(_APP_DIR, maker)} == REACHED_THROUGH[maker]
        assert _ungated(_APP_DIR, maker) == []

    @pytest.mark.parametrize("maker", sorted(GATED_THEMSELVES))
    def test_a_request_maker_that_gates_itself_asks_with_the_default(self, maker: str) -> None:
        leg = REQUEST_MAKERS[maker]
        found = [f for f in _functions_under(_APP_DIR) if f.name == maker]

        assert found and all(f.entry_gates[leg] > 0 for f in found)


def _tree(tmp_path: Path, body: str) -> Path:
    """A small application tree whose one module holds ``body`` after a
    request maker that nothing uses."""
    package = tmp_path / "tools"
    package.mkdir()
    (package / "data.py").write_text(
        "FINNHUB_LEG = 'finnhub'\n\n\ndef _finnhub_fetch(symbol):\n    return None\n\n\n" + body,
        encoding="utf-8",
    )
    return tmp_path


class TestTheScanSeesWhatItReports:
    """On a small tree, so the scan cannot pass by seeing nothing."""

    def test_a_new_way_in_is_seen(self, tmp_path: Path) -> None:
        root = _tree(
            tmp_path,
            "def fetch_extra(symbol):\n"
            "    if provider_leg_open(FINNHUB_LEG):\n"
            "        return _finnhub_fetch(symbol)\n",
        )

        assert {f.name for f in _ways_in(root, "_finnhub_fetch")} == {"fetch_extra"}
        assert _ungated(root, "_finnhub_fetch") == []

    @pytest.mark.parametrize(
        "body",
        [
            "def fetch_extra(symbol):\n    return _finnhub_fetch(symbol)\n",
            "def fetch_extra(symbol):\n"
            "    if provider_leg_open(FINNHUB_LEG, probe=False):\n"
            "        return _finnhub_fetch(symbol)\n",
        ],
        ids=["no-gate", "the-inner-look-as-the-gate"],
    )
    def test_a_way_in_without_an_entry_gate_is_listed(self, tmp_path: Path, body: str) -> None:
        assert _ungated(_tree(tmp_path, body), "_finnhub_fetch") == ["tools/data:fetch_extra"]

    def test_a_choke_point_that_asks_with_the_default_is_seen(self, tmp_path: Path) -> None:
        root = _tree(
            tmp_path,
            "def _finnhub_get(path):\n"
            "    if not provider_leg_open(FINNHUB_LEG):\n"
            "        return None\n"
            "    return {}\n",
        )

        found = [f for f in _functions_under(root) if f.name == "_finnhub_get"]

        assert (found[0].entry_gates[FINNHUB_LEG], found[0].inner_looks[FINNHUB_LEG]) == (1, 0)

    def test_a_new_request_maker_is_seen(self, tmp_path: Path) -> None:
        root = _tree(
            tmp_path,
            'def _stock_candles(symbol):\n    return _finnhub_get("/stock/candle", {})\n',
        )

        callers = [f for f in _functions_under(root) if f.calls & set(CHOKE_POINTS)]

        assert [f.name for f in callers] == ["_stock_candles"]

    def test_a_reference_outside_any_function_is_no_way_in(self, tmp_path: Path) -> None:
        root = _tree(tmp_path, '__all__ = ["_finnhub_fetch"]\n')

        assert _ways_in(root, "_finnhub_fetch") == []

    def test_a_reference_inside_a_nested_function_counts_for_its_enclosing_one(
        self, tmp_path: Path
    ) -> None:
        root = _tree(
            tmp_path,
            "def fetch_extra(symbol):\n"
            "    async def _go():\n"
            "        return _finnhub_fetch(symbol)\n"
            "    return _go()\n",
        )

        assert {f.name for f in _ways_in(root, "_finnhub_fetch")} == {"fetch_extra"}
