"""Database-independent job board connectors."""

from .ashby import AshbyConnector
from .base import BoardConfig, Connector, FetchResult, NormalizedJob
from .greenhouse import GreenhouseConnector

__all__ = [
    "AshbyConnector",
    "BoardConfig",
    "Connector",
    "FetchResult",
    "GreenhouseConnector",
    "NormalizedJob",
]
