"""Overview earnings window — the event calendar reaches the report.

Both report paths (pipeline state and ReAct tool payloads) now carry
financial_data; the overview discloses the next scheduled earnings as an
annotation-only block. Degraded conventions: a missing calendar, an empty
one, or a calendar of already-reported quarters omit the key entirely
(same convention as liquidity/sector_relative — absence is absence, not a
default date).
"""

from __future__ import annotations

from datetime import date, timedelta

from app.services.report_service import ReportService

TODAY = date.today()


def _data(financial: dict) -> dict:
    return {
        "symbols": ["TEST"],
        "query": "TEST earnings window",
        "market_data": {"TEST": {"symbol": "TEST", "current_price": 12.34}},
        "financial_data": financial,
    }


class TestOverviewEarningsWindow:
    def test_upcoming_date_disclosed_with_days_until(self) -> None:
        sections = ReportService.build_sections(
            _data(
                {
                    "TEST": {
                        "earnings_dates": [
                            {"date": (TODAY - timedelta(days=40)).isoformat()},
                            {"date": (TODAY + timedelta(days=21)).isoformat()},
                            {"date": (TODAY + timedelta(days=112)).isoformat()},
                        ]
                    }
                }
            )
        )

        earnings = sections["overview"]["market_summary"]["TEST"]["earnings"]
        assert earnings["next_earnings_date"] == (TODAY + timedelta(days=21)).isoformat()
        assert earnings["days_until"] == 21

    def test_no_financial_data_omits_the_key(self) -> None:
        sections = ReportService.build_sections(
            {
                "symbols": ["TEST"],
                "query": "q",
                "market_data": {"TEST": {"symbol": "TEST"}},
            }
        )

        assert "earnings" not in sections["overview"]["market_summary"]["TEST"]

    def test_empty_or_past_calendar_omits_the_key(self) -> None:
        for calendar in ([], [{"date": (TODAY - timedelta(days=5)).isoformat()}]):
            sections = ReportService.build_sections(_data({"TEST": {"earnings_dates": calendar}}))
            assert "earnings" not in sections["overview"]["market_summary"]["TEST"]

    def test_symbol_without_calendar_entry_is_degraded_not_broken(self) -> None:
        sections = ReportService.build_sections(
            _data({"OTHER": {"earnings_dates": [{"date": "2099-01-01"}]}})
        )

        assert "earnings" not in sections["overview"]["market_summary"]["TEST"]


class TestOverviewCalendarFallback:
    """CN leg (iteration 240): earnings_dates is the US feed and sits dark
    for A-shares while the statutory disclosure window rides event_calendar.
    The overview must fall back to the nearest earnings-type calendar event;
    non-earnings events are not a scheduled-earnings disclosure."""

    def test_statutory_event_fills_the_window_when_dates_dark(self) -> None:
        deadline = TODAY + timedelta(days=153)
        sections = ReportService.build_sections(
            _data(
                {
                    "TEST": {
                        "event_calendar": {
                            "upcoming": [
                                {
                                    "date": deadline.isoformat(),
                                    "type": "earnings_deadline",
                                    "title": "年报/一季报披露截止",
                                }
                            ]
                        }
                    }
                }
            )
        )

        earnings = sections["overview"]["market_summary"]["TEST"]["earnings"]
        assert earnings["next_earnings_date"] == deadline.isoformat()
        assert earnings["days_until"] == 153
        assert earnings["title"] == "年报/一季报披露截止"

    def test_earnings_dates_take_priority_over_calendar(self) -> None:
        sections = ReportService.build_sections(
            _data(
                {
                    "TEST": {
                        "earnings_dates": [{"date": (TODAY + timedelta(days=21)).isoformat()}],
                        "event_calendar": {
                            "upcoming": [
                                {
                                    "date": (TODAY + timedelta(days=10)).isoformat(),
                                    "type": "earnings_deadline",
                                    "title": "半年报披露截止",
                                }
                            ]
                        },
                    }
                }
            )
        )

        earnings = sections["overview"]["market_summary"]["TEST"]["earnings"]
        assert earnings["days_until"] == 21
        assert "title" not in earnings

    def test_non_earnings_events_do_not_fill_the_window(self) -> None:
        sections = ReportService.build_sections(
            _data(
                {
                    "TEST": {
                        "event_calendar": {
                            "upcoming": [
                                {
                                    "date": (TODAY + timedelta(days=5)).isoformat(),
                                    "type": "dividend",
                                    "title": "分红除权",
                                }
                            ]
                        }
                    }
                }
            )
        )

        assert "earnings" not in sections["overview"]["market_summary"]["TEST"]

    def test_nearest_earnings_event_wins(self) -> None:
        near, far = TODAY + timedelta(days=40), TODAY + timedelta(days=130)
        sections = ReportService.build_sections(
            _data(
                {
                    "TEST": {
                        "event_calendar": {
                            "upcoming": [
                                {
                                    "date": far.isoformat(),
                                    "type": "earnings_deadline",
                                    "title": "年报披露截止",
                                },
                                {
                                    "date": near.isoformat(),
                                    "type": "earnings",
                                    "title": "季报",
                                },
                            ]
                        }
                    }
                }
            )
        )

        earnings = sections["overview"]["market_summary"]["TEST"]["earnings"]
        assert earnings["days_until"] == 40
        assert earnings["next_earnings_date"] == near.isoformat()
