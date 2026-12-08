"""Status rules and the event -> application projection (pure functions).

Rules (ARCHITECTURE §4.4):

* **Manual** ``status_changed`` events may move to any status: the user is in
  control and can always correct.
* **Automatic** (origin ``gmail``/``ai``/``system``) status changes only follow
  :data:`AUTO_TRANSITIONS` (forward moves). The table is checked when an event
  is appended *and* again during every rebuild, so after an undo an automatic
  event that no longer fits the history is ignored instead of moving backwards.
* ``sent``, ``reply_human`` and ``interview_scheduled`` events imply a forward
  move (to ``sent``/``replied``/``interview``) only when that is a step forward
  from a non-terminal status (and, for automatic origins, allowed by the table).
* ``reply_auto``, ``bounce``, ``note``, ``follow_up_due`` and contact events
  never change the status. Nothing time-based exists: silence never rejects.

The projection is rebuilt from non-reverted events in
``(occurred_at, recorded_at, id)`` order.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.modules.applications.models import TERMINAL_STATUSES

AUTOMATIC_ORIGINS = frozenset({"gmail", "ai", "system"})

AUTO_TRANSITIONS: dict[str, frozenset[str]] = {
    "saved": frozenset({"sent"}),
    "preparing": frozenset({"sent"}),
    "sent": frozenset({"replied", "interview", "rejected"}),
    "replied": frozenset({"interview", "rejected", "offer"}),
    "interview": frozenset({"offer", "rejected"}),
    "offer": frozenset(),
    "rejected": frozenset(),
    "withdrawn": frozenset(),
    "closed": frozenset(),
}

# Forward order of the active pipeline (terminal statuses are outside it).
_RANK = {
    "saved": 0,
    "preparing": 1,
    "sent": 2,
    "replied": 3,
    "interview": 4,
    "offer": 5,
}

IMPLIED_TARGET = {
    "sent": "sent",
    "reply_human": "replied",
    "interview_scheduled": "interview",
}

# Events the user may undo (a ``reverted`` event is appended).
REVERSIBLE_TYPES = frozenset(
    {
        "status_changed",
        "sent",
        "reply_human",
        "reply_auto",
        "bounce",
        "interview_scheduled",
        "note",
        "follow_up_due",
    }
)


class EventLike(Protocol):
    @property
    def type(self) -> str: ...
    @property
    def origin(self) -> str: ...
    @property
    def to_status(self) -> str | None: ...
    @property
    def occurred_at(self) -> datetime: ...


def is_automatic(origin: str) -> bool:
    return origin in AUTOMATIC_ORIGINS


def auto_transition_allowed(current: str, target: str) -> bool:
    return target in AUTO_TRANSITIONS.get(current, frozenset())


def status_change_allowed(current: str, target: str, origin: str) -> bool:
    """Whether a ``status_changed`` event from ``origin`` may move
    ``current`` -> ``target``."""
    if target == current:
        return False
    if not is_automatic(origin):
        return True
    return auto_transition_allowed(current, target)


def implied_status(current: str, event_type: str, origin: str) -> str | None:
    """Status implied by a non-``status_changed`` event, or None."""
    target = IMPLIED_TARGET.get(event_type)
    if target is None or current in TERMINAL_STATUSES:
        return None
    if _RANK[target] <= _RANK[current]:
        return None
    if is_automatic(origin) and not auto_transition_allowed(current, target):
        return None
    return target


SIGNAL_SENT = "sent"
SIGNAL_REPLY = "reply"
SIGNAL_INTERVIEW = "interview"
_EVENT_SIGNALS = {
    "sent": SIGNAL_SENT,
    "reply_human": SIGNAL_REPLY,
    "interview_scheduled": SIGNAL_INTERVIEW,
}
_STATUS_SIGNALS = {
    "sent": SIGNAL_SENT,
    "replied": SIGNAL_REPLY,
    "interview": SIGNAL_INTERVIEW,
}


@dataclass(frozen=True)
class Projection:
    status: str
    status_origin: str
    applied_at: datetime | None
    last_human_reply_at: datetime | None
    last_activity_at: datetime | None
    # (event index, signal) for every sent / human reply / interview signal:
    # an event of that type, or an *effective* transition into the matching
    # status. Overview metrics and follow-ups use these, so a status change
    # that a rebuild ignores never counts.
    signals: tuple[tuple[int, str], ...] = ()


def project(events: Sequence[EventLike]) -> Projection:
    """Fold non-reverted events (already ordered) into the projection.

    The ``created`` event initialises the projection whatever its position,
    so a backdated event recorded after creation (e.g. "sent yesterday" on an
    application created today) is applied on top of it, never overwritten."""
    status, status_origin = "saved", "manual"
    for event in events:
        if event.type == "created" and event.to_status:
            status, status_origin = event.to_status, event.origin
            break
    applied_at: datetime | None = None
    last_reply: datetime | None = None
    last_activity: datetime | None = None
    signals: list[tuple[int, str]] = []
    for i, event in enumerate(events):
        if event.type == "reverted":
            continue
        last_activity = (
            event.occurred_at
            if last_activity is None
            else max(last_activity, event.occurred_at)
        )
        new_status: str | None = None
        if event.type == "created":
            pass
        elif event.type == "status_changed" and event.to_status:
            if status_change_allowed(status, event.to_status, event.origin):
                new_status = event.to_status
        else:
            new_status = implied_status(status, event.type, event.origin)
        event_signal = _EVENT_SIGNALS.get(event.type)
        status_signal = _STATUS_SIGNALS.get(new_status or "")
        if new_status is not None:
            status, status_origin = new_status, event.origin
        for signal in dict.fromkeys(x for x in (event_signal, status_signal) if x):
            signals.append((i, signal))
            if signal == SIGNAL_SENT and applied_at is None:
                applied_at = event.occurred_at
        if event.type == "reply_human":
            last_reply = (
                event.occurred_at
                if last_reply is None
                else max(last_reply, event.occurred_at)
            )
    return Projection(
        status, status_origin, applied_at, last_reply, last_activity, tuple(signals)
    )


@dataclass(frozen=True)
class FollowUpDecision:
    """Whether an open follow-up should exist and for which event."""

    want_open: bool
    sent_event_index: int | None  # index of the anchoring sent signal
    reason: str | None  # why it should not be open (cancel_reason)


def follow_up_decision(
    events: Sequence[EventLike], proj: Projection
) -> FollowUpDecision:
    """An open follow-up exists for the latest sent signal (a ``sent`` event
    or an effective move to Sent) while the application waits for an answer:
    status ``sent``, or ``replied`` where the reply came before that latest
    message and nothing answered it yet (a new outbound message after a
    reply). Otherwise it is cancelled with a reason. ``events`` must already
    exclude reverted events and be the sequence ``proj`` was built from."""
    status = proj.status
    sent_indices = [i for i, sig in proj.signals if sig == SIGNAL_SENT]
    if not sent_indices:
        return FollowUpDecision(False, None, "sent_reverted")
    latest_sent = sent_indices[-1]
    # Events are in projection order, so indices order them in time.
    answers = [i for i, sig in proj.signals if sig in (SIGNAL_REPLY, SIGNAL_INTERVIEW)]
    answered_after = any(i > latest_sent for i in answers)
    answered_before = any(i < latest_sent for i in answers)
    if status == "sent" or (
        status == "replied" and answered_before and not answered_after
    ):
        return FollowUpDecision(True, latest_sent, None)
    if status in ("replied", "interview", "offer", "rejected", "withdrawn", "closed"):
        reason = {
            "replied": "reply_received",
            "interview": "interview",
            "offer": "offer",
        }.get(status, status)
        return FollowUpDecision(False, latest_sent, reason)
    return FollowUpDecision(False, latest_sent, "status_" + status)
