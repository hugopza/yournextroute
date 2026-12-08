from datetime import UTC, datetime


def utcnow() -> datetime:
    """Timezone-aware current time in UTC. All persisted timestamps use UTC."""
    return datetime.now(UTC)
