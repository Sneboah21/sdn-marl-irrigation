"""
contracts.py

Defines the shared contract between the RL Environment and the SDN layer.

This module should ONLY contain shared data models and helper functions.

Allowed:
✓ Dataclasses
✓ Serialization helpers
✓ Zone ID conversion helpers

Not allowed:
✗ File I/O
✗ Networking
✗ Mininet
✗ Ryu
✗ RL algorithms
✗ Environment stepping
"""

from __future__ import annotations

import time
from dataclasses import dataclass, asdict
from typing import Dict


# ============================================================
# Zone ID conversion
# ============================================================

def env_to_network_zone(env_zone: int) -> int:
    """
    Convert RL environment indexing (0-based)
    to SDN indexing (1-based).

    Example:
        Env Zone 0 -> Network Zone 1
    """
    return env_zone + 1


def network_to_env_zone(network_zone: int) -> int:
    """
    Convert SDN indexing (1-based)
    back to RL environment indexing (0-based).
    """
    return network_zone - 1


# ============================================================
# Weather State
# ============================================================

@dataclass
class WeatherState:
    """
    Global weather information.

    Produced by the weather station.
    """

    temperature_c: float
    humidity: float
    wind_mps: float
    rainfall_mm: float
    solar_radiation: float

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "WeatherState":
        return cls(**data)


# ============================================================
# Network State
# ============================================================

@dataclass
class NetworkState:
    """
    Global SDN metrics produced by the controller.
    """

    latency_ms: float
    packet_loss: float
    queue_occupancy: float
    throughput_utilization: float
    congestion_level: int

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "NetworkState":
        return cls(**data)


# ============================================================
# Farm Metadata
# ============================================================

@dataclass
class FarmMetadata:
    """
    Metadata about the current simulation.
    """

    step: int
    timestamp: float
    farm_profile: str

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "FarmMetadata":
        return cls(**data)


# ============================================================
# Zone State
# ============================================================

@dataclass
class ZoneState:
    """
    Observable state of a single agricultural zone.

    Only include information that a real field sensor
    could realistically measure.
    """

    zone_id: int

    soil_moisture: float
    soil_temperature_c: float
    humidity_local: float

    crop_health: float
    crop_stage_idx: int

    timestamp: float

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "ZoneState":
        return cls(**data)


# ============================================================
# Farm Snapshot
# ============================================================

@dataclass
class FarmSnapshot:
    """
    Complete snapshot shared between the RL environment
    and the SDN layer.
    """

    metadata: FarmMetadata
    weather: WeatherState
    network: NetworkState
    zones: Dict[int, ZoneState]

    def to_dict(self) -> Dict:
        return {
            "metadata": self.metadata.to_dict(),
            "weather": self.weather.to_dict(),
            "network": self.network.to_dict(),
            "zones": {
                str(zone_id): zone.to_dict()
                for zone_id, zone in self.zones.items()
            },
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "FarmSnapshot":
        metadata = FarmMetadata.from_dict(data["metadata"])
        weather = WeatherState.from_dict(data["weather"])
        network = NetworkState.from_dict(data["network"])

        zones = {
            int(zone_id): ZoneState.from_dict(zone_data)
            for zone_id, zone_data in data["zones"].items()
        }

        return cls(
            metadata=metadata,
            weather=weather,
            network=network,
            zones=zones,
        )


# ============================================================
# Snapshot Factory
# ============================================================

def create_snapshot(
    step: int,
    farm_profile: str,
    weather: WeatherState,
    network: NetworkState,
    zones: Dict[int, ZoneState],
) -> FarmSnapshot:
    """
    Convenience helper used by SnapshotBuilder.
    """

    metadata = FarmMetadata(
        step=step,
        timestamp=time.time(),
        farm_profile=farm_profile,
    )

    return FarmSnapshot(
        metadata=metadata,
        weather=weather,
        network=network,
        zones=zones,
    )