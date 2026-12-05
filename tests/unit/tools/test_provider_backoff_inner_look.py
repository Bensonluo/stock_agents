"""The look inside an attempt: ``provider_leg_open(..., probe=False)``.

A path may ask the back-off twice for one attempt: where it starts, to leave
a held leg out, and at its choke point, where the request is made. Asked with
the default both times, the two looks compete for the one probe a pause lets
through: the entry takes it and the choke point is refused, so no request is
made and nothing reports, and the leg never reopens. The look inside an
attempt follows the pause and leaves the probe to the entry. The state
machine is covered by ``test_provider_backoff``; pure offline unit tests.
"""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.tools.data.provider_backoff import (
    PROVIDER_FAILURE,
    SYMBOL_FAILURE,
    ProviderBackoff,
    note_provider_result,
    provider_backoff_snapshot,
    provider_leg_open,
)
from tests.unit.tools.backoff_support import (
    Clock,
    make_machine,
    paused_machine,
    use_clock,
)


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _probing_machine(clock: Clock) -> ProviderBackoff:
    """A machine whose leg ``p`` is probing: the pause ended and an entry took the probe."""
    machine = paused_machine(clock)
    clock.advance(300.0)
    assert machine.try_acquire("p") is True
    assert machine.snapshot()["p"]["state"] == "probing"
    return machine


class TestTheLookInsideAnAttempt:
    """``try_acquire(..., probe=False)`` on the state machine."""

    def test_a_closed_leg_passes(self, clock: Clock) -> None:
        machine = make_machine(clock)

        assert machine.try_acquire("p", probe=False) is True

        assert machine.snapshot() == {}

    def test_another_leg_passes_while_one_is_paused(self, clock: Clock) -> None:
        machine = paused_machine(clock)

        assert machine.try_acquire("other", probe=False) is True

        assert set(machine.snapshot()) == {"p"}

    def test_a_paused_leg_is_refused_and_counts_the_request(self, clock: Clock) -> None:
        machine = paused_machine(clock)

        assert machine.try_acquire("p", probe=False) is False
        assert machine.try_acquire("p", probe=False) is False

        row = machine.snapshot()["p"]
        assert (row["state"], row["skipped"]) == ("paused", 2)

    def test_a_pause_whose_time_has_passed_leaves_the_probe_to_the_entry(
        self, clock: Clock
    ) -> None:
        machine = paused_machine(clock)
        clock.advance(300.0)

        assert machine.try_acquire("p", probe=False) is False

        row = machine.snapshot()["p"]
        assert (row["state"], row["skipped"]) == ("paused", 1)

    def test_the_probe_an_entry_took_covers_the_requests_after_it(self, clock: Clock) -> None:
        machine = _probing_machine(clock)

        assert machine.try_acquire("p", probe=False) is True
        assert machine.try_acquire("p", probe=False) is True

        row = machine.snapshot()["p"]
        assert (row["state"], row["skipped"]) == ("probing", 0)

    def test_another_entry_during_the_probe_is_still_refused(self, clock: Clock) -> None:
        machine = _probing_machine(clock)

        assert machine.try_acquire("p") is False

        assert machine.snapshot()["p"]["skipped"] == 1

    def test_a_failed_probe_holds_the_requests_behind_it(self, clock: Clock) -> None:
        """The first request of a probe the provider refuses again pauses the
        leg at once; the requests behind it in the same attempt are not made."""
        machine = _probing_machine(clock)
        machine.note_result("p", PROVIDER_FAILURE)

        assert machine.try_acquire("p", probe=False) is False

        row = machine.snapshot()["p"]
        assert (row["state"], row["cooldown_seconds"], row["skipped"]) == ("paused", 600.0, 1)

    @pytest.mark.parametrize("answer", ["ok", SYMBOL_FAILURE], ids=["served", "no-data"])
    def test_an_answered_probe_ends_the_hold_for_the_requests_after_it(
        self, clock: Clock, answer: str
    ) -> None:
        machine = _probing_machine(clock)
        machine.note_result("p", answer)

        assert machine.try_acquire("p", probe=False) is True

        assert machine.snapshot() == {}

    def test_a_probe_that_never_reports_does_not_keep_the_look_waiting(self, clock: Clock) -> None:
        """Only an entry replaces a probe whose caller never reported."""
        machine = _probing_machine(clock)
        clock.advance(300.0)

        assert machine.try_acquire("p", probe=False) is True

        assert machine.snapshot()["p"]["state"] == "probing"


class TestTheModuleFunction:
    """``provider_leg_open`` passes the look through to the registry."""

    def test_a_held_leg_refuses_the_request_and_counts_it(self) -> None:
        for _ in range(3):
            note_provider_result("p", PROVIDER_FAILURE)

        assert provider_leg_open("p", probe=False) is False

        assert provider_backoff_snapshot()["p"]["skipped"] == 1

    def test_a_pause_that_is_over_still_holds_the_probe_for_an_entry(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = Clock()
        use_clock(monkeypatch, clock)
        for _ in range(3):
            note_provider_result("p", PROVIDER_FAILURE)
        clock.advance(300.0)

        assert provider_leg_open("p", probe=False) is False

        assert provider_backoff_snapshot()["p"]["state"] == "paused"
        assert provider_leg_open("p") is True  # the entry
        assert provider_leg_open("p", probe=False) is True  # its request

    def test_switched_off_the_look_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for _ in range(3):
            note_provider_result("p", PROVIDER_FAILURE)
        monkeypatch.setattr(get_settings(), "provider_backoff_enabled", False)

        assert provider_leg_open("p", probe=False) is True
        assert provider_backoff_snapshot() == {}
