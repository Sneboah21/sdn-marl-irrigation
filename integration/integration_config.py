"""
integration_config.py

Central configuration for the RL-SDN integration layer.

This module contains only integration-specific constants and helpers.
It does not import Mininet, Ryu, sockets, SDN traffic components, or
the RL environment.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


INTEGRATION_ROOT = Path(__file__).resolve().parent

# Default snapshot output written by the environment-side publisher.
DEFAULT_SNAPSHOT_PATH = INTEGRATION_ROOT / "farm_snapshot.json"
ACTION_PATH = INTEGRATION_ROOT / "farm_action.json"
DEFAULT_RUNTIME_CONFIG_PATH = INTEGRATION_ROOT / "runtime_config.json"

DEFAULT_PUBLISH_INTERVAL_SECONDS = 1.0
DEFAULT_ZONE_COUNT = 4

def normalize_zone_count(zones: int) -> int:
    """
    Validate and normalize the configured number of irrigation zones.
    """
    if zones <= 0:
        raise ValueError("zones must be a positive integer")
    return int(zones)


@dataclass(frozen=True)
class IntegrationRuntimeConfig:
    """
    Shared runtime configuration consumed by both the RL-side publisher
    and the SDN-side topology launcher.
    """

    zones: int = DEFAULT_ZONE_COUNT

    def to_dict(self) -> dict:
        return {"zones": normalize_zone_count(self.zones)}

    @classmethod
    def from_dict(cls, data: dict) -> "IntegrationRuntimeConfig":
        return cls(zones=normalize_zone_count(data.get("zones", DEFAULT_ZONE_COUNT)))


def load_runtime_config(
    config_path: Path = DEFAULT_RUNTIME_CONFIG_PATH,
) -> IntegrationRuntimeConfig:
    """
    Load the shared integration runtime configuration.

    When no file exists yet, the integration-wide defaults are returned.
    """
    if not config_path.exists():
        return IntegrationRuntimeConfig()

    payload = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Runtime config at {config_path} must contain a JSON object")
    return IntegrationRuntimeConfig.from_dict(payload)


def save_runtime_config(
    config: IntegrationRuntimeConfig,
    config_path: Path = DEFAULT_RUNTIME_CONFIG_PATH,
) -> Path:
    """
    Persist the active integration runtime configuration for cross-process use.
    """
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        json.dumps(config.to_dict(), indent=2) + "\n",
        encoding="utf-8",
    )
    return config_path


def resolve_zone_count(
    explicit_zones: Optional[int] = None,
    *,
    prefer_persisted: bool = True,
    persist_resolved: bool = False,
    config_path: Path = DEFAULT_RUNTIME_CONFIG_PATH,
) -> int:
    """
    Resolve the zone count from one canonical source of truth.

    Resolution order:
    1. Explicit caller-provided value, if present.
    2. Persisted integration runtime config, if enabled and present.
    3. Integration-wide default.
    """
    if explicit_zones is not None:
        zones = normalize_zone_count(explicit_zones)
    elif prefer_persisted and config_path.exists():
        zones = load_runtime_config(config_path).zones
    else:
        zones = DEFAULT_ZONE_COUNT

    if persist_resolved:
        save_runtime_config(IntegrationRuntimeConfig(zones=zones), config_path)

    return zones

# Future integration constants can be colocated here to avoid hardcoding
# behavior throughout the integration package.
