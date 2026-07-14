"""
Integration package exports for RL-SDN bridging components.
"""

from integration.contracts import *
from integration.file_state_store import FileZoneStateStore
from integration.integration_config import (
    DEFAULT_PUBLISH_INTERVAL_SECONDS,
    DEFAULT_SNAPSHOT_PATH,
)
from integration.snapshot_builder import SnapshotBuilder
from integration.state_store import ZoneStateStore


def __getattr__(name: str):
    if name == "EnvStatePublisher":
        from integration.env_state_publisher import EnvStatePublisher

        return EnvStatePublisher
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
