"""Provider-level back-off: the state machine on an injected clock.

A provider that rate-limits or drops the connection fails every symbol the
same way, and each extra attempt prolongs the block (the AKShare FAQ on the
East Money limit: calls made during the wait extend it). A leg therefore
pauses after a few consecutive provider-level failures and lets a single probe
through when the pause ends; a failed probe doubles the next pause up to a
cap. These tests pin the threshold, the pause, the single probe, the snapshot
and the switch, and thread safety — the fetcher's sync legs execute inside
asyncio.to_thread workers, so concurrent calls are the production shape. The
module-level functions are covered by ``test_provider_backoff_module``, the
fetcher legs that consult the gate by ``test_provider_backoff_wiring``. Pure
offline unit tests: no fetcher, no network.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from app.tools.data.provider_backoff import (
    PROVIDER_FAILURE,
    SYMBOL_FAILURE,
    BackoffConfig,
    ProviderBackoff,
    reset_provider_backoff,
)
from tests.unit.tools.backoff_support import (
    CLOSED_ROW,
    ROW_KEYS,
    fail_times,
    make_machine,
    paused_machine,
)
from tests.unit.tools.backoff_support import (
    Clock as _Clock,
)


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture(autouse=True)
def _isolated_registry():
    reset_provider_backoff()
    yield
    reset_provider_backoff()


class TestThreshold:
    def test_a_closed_leg_is_acquired_and_reports_nothing(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        assert machine.try_acquire("yfinance-hist") is True
        assert machine.snapshot() == {}

    def test_an_empty_name_is_no_leg_at_all(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        assert machine.try_acquire("") is True
        machine.note_result("", PROVIDER_FAILURE)

        assert machine.snapshot() == {}

    def test_failures_below_the_threshold_keep_the_leg_open(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "p", 2)

        assert machine.try_acquire("p") is True
        assert machine.snapshot() == {}  # nothing to act on until the leg pauses
        machine.note_result("p", PROVIDER_FAILURE)
        assert machine.try_acquire("p") is False

    def test_the_third_consecutive_failure_pauses_the_leg(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "p", 3)

        assert machine.try_acquire("p") is False
        row = machine.snapshot()["p"]
        assert row["state"] == "paused"
        assert row["consecutive_failures"] == 3
        assert row["cooldown_seconds"] == 300.0
        assert row["escalations"] == 0
        assert row["skipped"] == 1

    def test_the_threshold_is_a_dial(self, clock: _Clock) -> None:
        machine = make_machine(clock, failure_threshold=5)

        fail_times(machine, "p", 4)
        assert machine.try_acquire("p") is True
        machine.note_result("p", PROVIDER_FAILURE)
        assert machine.try_acquire("p") is False

    def test_a_symbol_failure_resets_the_run(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "p", 2)
        machine.note_result("p", SYMBOL_FAILURE)
        fail_times(machine, "p", 2)
        assert machine.try_acquire("p") is True
        machine.note_result("p", PROVIDER_FAILURE)
        assert machine.try_acquire("p") is False

    def test_a_success_resets_the_run(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "p", 2)
        machine.note_result("p", "ok")
        fail_times(machine, "p", 2)
        assert machine.try_acquire("p") is True

    def test_interleaved_single_failures_never_pause(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        for _ in range(10):
            machine.note_result("p", PROVIDER_FAILURE)
            machine.note_result("p", SYMBOL_FAILURE)
            assert machine.try_acquire("p") is True

    def test_legs_are_independent(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "yfinance-hist", 3)

        assert machine.try_acquire("akshare-cn-hist") is True
        assert set(machine.snapshot()) == {"yfinance-hist"}

    def test_an_unknown_result_or_an_empty_name_changes_nothing(self, clock: _Clock) -> None:
        machine = make_machine(clock)

        fail_times(machine, "p", 2)
        machine.note_result("p", "exploded")  # neither resets the run nor counts
        machine.note_result("", PROVIDER_FAILURE)
        assert machine.try_acquire("") is True
        machine.note_result("p", PROVIDER_FAILURE)

        assert machine.try_acquire("p") is False  # the run reached the threshold
        assert set(machine.snapshot()) == {"p"}


class TestPause:
    def test_every_attempt_during_the_pause_is_skipped_and_counted(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        assert [machine.try_acquire("p") for _ in range(5)] == [False] * 5
        assert machine.snapshot()["p"]["skipped"] == 5

    def test_the_pause_holds_until_the_cooldown_has_passed(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        clock.advance(299.0)
        assert machine.try_acquire("p") is False
        clock.advance(1.0)
        assert machine.try_acquire("p") is True

    def test_a_late_failure_does_not_extend_or_escalate_the_pause(self, clock: _Clock) -> None:
        """The other calls of the wave that tripped the leg are still in
        flight; their failures are already accounted for by the pause."""
        machine = paused_machine(clock)
        paused_until = machine.snapshot()["p"]["paused_until"]

        clock.advance(10.0)
        fail_times(machine, "p", 2)

        row = machine.snapshot()["p"]
        assert row["state"] == "paused"
        assert row["paused_until"] == paused_until
        assert row["cooldown_seconds"] == 300.0
        assert row["escalations"] == 0
        assert row["consecutive_failures"] == 5
        clock.advance(290.0)  # the deadline set when the leg was paused
        assert machine.try_acquire("p") is True  # the probe is let through on time
        assert machine.snapshot()["p"]["state"] == "probing"

    def test_a_late_success_reopens_the_leg(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        machine.note_result("p", "ok")

        assert machine.snapshot() == {}
        assert machine.try_acquire("p") is True

    def test_the_cooldown_is_a_dial(self, clock: _Clock) -> None:
        machine = paused_machine(clock, 20.0, cooldown_seconds=20.0)

        clock.advance(19.0)
        assert machine.try_acquire("p") is False
        clock.advance(1.0)
        assert machine.try_acquire("p") is True


class TestProbe:
    def test_exactly_one_probe_is_let_through(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        clock.advance(300.0)
        assert machine.try_acquire("p") is True
        assert machine.snapshot()["p"]["state"] == "probing"
        assert machine.try_acquire("p") is False  # the probe is still in flight
        assert machine.snapshot()["p"]["skipped"] == 1

    def test_a_successful_probe_reopens_the_leg_and_resets_the_escalation(
        self, clock: _Clock
    ) -> None:
        machine = paused_machine(clock)
        for _ in range(2):  # two failed probes: 300 -> 600 -> 1200
            clock.advance(machine.snapshot()["p"]["cooldown_seconds"])
            machine.try_acquire("p")
            machine.note_result("p", PROVIDER_FAILURE)
        assert machine.snapshot()["p"]["cooldown_seconds"] == 1200.0

        clock.advance(1200.0)
        assert machine.try_acquire("p") is True
        machine.note_result("p", "ok")

        assert machine.snapshot() == {}
        fail_times(machine, "p", 3)
        assert machine.snapshot()["p"]["cooldown_seconds"] == 300.0
        assert machine.snapshot()["p"]["escalations"] == 0

    def test_a_symbol_result_during_the_probe_reopens_the_leg(self, clock: _Clock) -> None:
        """An empty frame is an answer: the provider is reachable again."""
        machine = paused_machine(clock)

        clock.advance(300.0)
        machine.try_acquire("p")
        machine.note_result("p", SYMBOL_FAILURE)

        assert machine.snapshot() == {}  # closed, and nothing left to report
        assert machine.try_acquire("p") is True

    def test_each_failed_probe_doubles_the_pause_up_to_the_cap(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        for cooldown, escalations in ((600.0, 1), (1200.0, 2), (1800.0, 3), (1800.0, 4)):
            clock.advance(machine.snapshot()["p"]["cooldown_seconds"])
            assert machine.try_acquire("p") is True
            machine.note_result("p", PROVIDER_FAILURE)
            row = machine.snapshot()["p"]
            assert row["state"] == "paused"
            assert row["cooldown_seconds"] == cooldown
            assert row["escalations"] == escalations

    def test_the_cap_is_a_dial(self, clock: _Clock) -> None:
        machine = paused_machine(clock, max_cooldown_seconds=450.0)

        clock.advance(300.0)
        machine.try_acquire("p")
        machine.note_result("p", PROVIDER_FAILURE)
        assert machine.snapshot()["p"]["cooldown_seconds"] == 450.0

    def test_a_probe_that_never_reports_is_replaced_after_the_cooldown(self, clock: _Clock) -> None:
        """A caller cancelled while its probe is in flight never reports. The
        leg must not stay half-open for the life of the process."""
        machine = paused_machine(clock)

        clock.advance(300.0)
        assert machine.try_acquire("p") is True
        clock.advance(299.0)
        assert machine.try_acquire("p") is False
        clock.advance(1.0)
        assert machine.try_acquire("p") is True

        # The replacement is a single probe too, and it reports on the whole wait.
        assert machine.try_acquire("p") is False
        clock.advance(1.0)
        machine.note_result("p", PROVIDER_FAILURE)
        row = machine.snapshot()["p"]
        # Two attempts were refused: one during the first probe, one after its replacement.
        assert (row["cooldown_seconds"], row["escalations"], row["skipped"]) == (600.0, 1, 2)


class TestSnapshotAndReset:
    def test_a_paused_row_names_when_the_pause_ends(self, clock: _Clock) -> None:
        machine = make_machine(clock)
        before = datetime.now().astimezone()

        fail_times(machine, "p", 3)

        after = datetime.now().astimezone()
        row = machine.snapshot()["p"]
        assert set(row) == ROW_KEYS
        ends = datetime.fromisoformat(row["paused_until"])
        assert ends.utcoffset() == before.utcoffset()  # a browser can place it
        # The line names whole seconds, so it may sit up to one second early.
        assert before + timedelta(seconds=299) <= ends <= after + timedelta(seconds=300)

    def test_a_probing_row_has_no_pause_end(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        clock.advance(300.0)
        machine.try_acquire("p")

        row = machine.snapshot()["p"]
        assert row["state"] == "probing"
        assert row["paused_until"] is None

    def test_a_reopened_leg_is_dropped_once_nothing_is_left_to_report(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        clock.advance(300.0)
        machine.try_acquire("p")
        machine.note_result("p", "ok")

        assert machine.snapshot() == {}

    def test_skip_counts_stay_visible_after_the_leg_reopens(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        machine.try_acquire("p")
        clock.advance(300.0)
        machine.try_acquire("p")
        machine.note_result("p", "ok")

        assert machine.snapshot()["p"] == {**CLOSED_ROW, "skipped": 1}

    def test_skip_counts_are_a_running_total_across_pauses(self, clock: _Clock) -> None:
        """A load differences the count to disclose its own skips, so a new
        pause must not reset it."""
        machine = paused_machine(clock)
        machine.try_acquire("p")
        clock.advance(300.0)
        machine.try_acquire("p")
        machine.note_result("p", "ok")

        fail_times(machine, "p", 3)
        assert machine.try_acquire("p") is False

        row = machine.snapshot()["p"]
        assert row["state"] == "paused"
        assert row["skipped"] == 2
        assert row["escalations"] == 0  # a fresh run after a recovery

    def test_snapshot_is_a_copy(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        snapshot = machine.snapshot()
        snapshot["p"]["skipped"] = 999

        assert machine.snapshot()["p"]["skipped"] == 0

    def test_reset_clears_every_leg(self, clock: _Clock) -> None:
        machine = paused_machine(clock)

        machine.reset()

        assert machine.snapshot() == {}
        assert machine.try_acquire("p") is True


class TestSwitch:
    def test_switched_off_every_leg_stays_open_and_nothing_is_reported(self, clock: _Clock) -> None:
        config = BackoffConfig(enabled=False)
        machine = ProviderBackoff(lambda: config, clock)

        fail_times(machine, "p", 10)

        assert machine.try_acquire("p") is True
        assert machine.snapshot() == {}

    def test_an_unexpired_pause_applies_again_once_the_switch_is_back_on(
        self, clock: _Clock
    ) -> None:
        config = BackoffConfig()
        flag = {"enabled": True}
        machine = ProviderBackoff(lambda: replace(config, enabled=flag["enabled"]), clock)
        fail_times(machine, "p", 3)

        flag["enabled"] = False
        assert machine.try_acquire("p") is True
        flag["enabled"] = True
        assert machine.try_acquire("p") is False


class TestConcurrency:
    def test_exactly_one_probe_is_let_through_under_contention(self, clock: _Clock) -> None:
        machine = paused_machine(clock)
        clock.advance(300.0)
        contenders = 12
        barrier = threading.Barrier(contenders)

        def _contend(_: int) -> bool:
            barrier.wait()
            return machine.try_acquire("p")

        with ThreadPoolExecutor(max_workers=contenders) as pool:
            results = list(pool.map(_contend, range(contenders)))

        assert sum(results) == 1
        assert machine.snapshot()["p"]["skipped"] == contenders - 1

    def test_concurrent_failures_lose_no_count(self, clock: _Clock) -> None:
        workers, per_worker = 10, 20
        machine = make_machine(clock, failure_threshold=workers * per_worker + 1)
        barrier = threading.Barrier(workers)

        def _hammer() -> None:
            barrier.wait()
            fail_times(machine, "p", per_worker)

        threads = [threading.Thread(target=_hammer) for _ in range(workers)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert machine.try_acquire("p") is True  # 200 of the 201 failures it takes
        machine.note_result("p", PROVIDER_FAILURE)
        assert machine.try_acquire("p") is False  # the very next one is the 201st
