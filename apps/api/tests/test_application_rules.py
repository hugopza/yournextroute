"""Pure status rules and projection (no database)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest

from app.modules.applications import projection
from app.modules.applications.models import STATUSES

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@dataclass
class Ev:
    type: str
    origin: str = "manual"
    to_status: str | None = None
    occurred_at: datetime = T0


def at(hours: int) -> datetime:
    return T0 + timedelta(hours=hours)


@pytest.mark.parametrize("current", STATUSES)
@pytest.mark.parametrize("target", STATUSES)
def test_manual_any_to_any(current: str, target: str) -> None:
    assert projection.status_change_allowed(current, target, "manual") is (
        current != target
    )


@pytest.mark.parametrize(
    ("current", "target", "allowed"),
    [
        ("saved", "sent", True),
        ("preparing", "sent", True),
        ("sent", "replied", True),
        ("sent", "interview", True),
        ("sent", "rejected", True),
        ("replied", "offer", True),
        ("interview", "offer", True),
        ("interview", "rejected", True),
        ("saved", "replied", False),
        ("sent", "offer", False),
        ("replied", "sent", False),
        ("offer", "rejected", False),
        ("sent", "withdrawn", False),
        ("sent", "closed", False),
        ("rejected", "sent", False),
    ],
)
def test_automatic_transition_table(current: str, target: str, allowed: bool) -> None:
    for origin in ("gmail", "ai"):
        assert projection.status_change_allowed(current, target, origin) is allowed


def test_projection_folds_events() -> None:
    events = [
        Ev("created", to_status="preparing", occurred_at=at(0)),
        Ev("sent", occurred_at=at(1)),
        Ev("reply_auto", origin="gmail", occurred_at=at(2)),
        Ev("bounce", origin="gmail", occurred_at=at(2)),
        Ev("follow_up_due", origin="system", occurred_at=at(200)),
        Ev("reply_human", origin="gmail", occurred_at=at(3)),
    ]
    p = projection.project(sorted(events, key=lambda e: e.occurred_at))
    assert p.status == "replied"
    assert p.status_origin == "gmail"
    assert p.applied_at == at(1)
    assert p.last_human_reply_at == at(3)
    assert p.last_activity_at == at(200)


def test_silence_and_auto_ack_never_change_status() -> None:
    events = [Ev("created", to_status="saved"), Ev("sent", occurred_at=at(1))]
    for t in ("reply_auto", "bounce", "note", "follow_up_due"):
        events.append(Ev(t, origin="system", occurred_at=at(500)))
    assert projection.project(events).status == "sent"


def test_rebuild_rechecks_automatic_events() -> None:
    # Without the manual "sent", a gmail rejection from "saved" is ignored.
    events = [
        Ev("created", to_status="saved"),
        Ev("status_changed", origin="gmail", to_status="rejected", occurred_at=at(2)),
    ]
    assert projection.project(events).status == "saved"


def decide(events: list[Ev]) -> projection.FollowUpDecision:
    return projection.follow_up_decision(events, projection.project(events))


def test_follow_up_decision() -> None:
    sent = [Ev("created", to_status="saved"), Ev("sent", occurred_at=at(1))]
    d = decide(sent)
    assert d.want_open and d.sent_event_index == 1
    replied = [*sent, Ev("reply_human", occurred_at=at(2))]
    d = decide(replied)
    assert not d.want_open and d.reason == "reply_received"
    # A new message after the reply waits for an answer again.
    again = [*replied, Ev("sent", occurred_at=at(3))]
    d = decide(again)
    assert d.want_open and d.sent_event_index == 3
    # Manual move to Replied: no follow-up.
    moved = [*sent, Ev("status_changed", to_status="replied", occurred_at=at(2))]
    assert not decide(moved).want_open
    assert decide(sent[:1]).reason == "sent_reverted"


def test_manual_move_to_sent_anchors_follow_up() -> None:
    events = [
        Ev("created", to_status="preparing"),
        Ev("status_changed", to_status="sent", occurred_at=at(1)),
    ]
    p = projection.project(events)
    assert p.status == "sent" and p.applied_at == at(1)
    assert p.signals == ((1, projection.SIGNAL_SENT),)
    d = projection.follow_up_decision(events, p)
    assert d.want_open and d.sent_event_index == 1


def test_created_initialises_even_when_backdated_event_sorts_first() -> None:
    # Created today, "sent yesterday" recorded afterwards: sorts before created.
    events = [
        Ev("sent", occurred_at=at(-24)),
        Ev("created", to_status="saved", occurred_at=at(0)),
    ]
    p = projection.project(events)
    assert p.status == "sent"
    assert p.applied_at == at(-24)
    assert decide(events).want_open


def test_ineffective_status_change_is_not_a_signal() -> None:
    events = [
        Ev("created", to_status="saved"),
        Ev("status_changed", origin="gmail", to_status="replied", occurred_at=at(2)),
    ]
    assert projection.project(events).signals == ()
