"""
contracts.py

Defines the shared contract between the RL Environment and the SDN layer.

This module should ONLY contain shared data models and helper functions.

Allowed:
    Dataclasses
    Serialization helpers
    Zone ID conversion helpers

Not allowed:
    File I/O
    Networking
    Mininet
    Ryu
    RL algorithms
    Environment stepping
"""

from __future__ import annotations

import time
from dataclasses import dataclass, asdict, field
from typing import Dict, Literal, Optional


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


# ============================================================
# Zone Action
# ============================================================

ACTION_SCHEMA_VERSION = "1.0"

Command = Literal["OPEN", "CLOSE", "SET_FLOW"]


@dataclass
class ZoneAction:
    """
    A single zone's irrigation decision for one control step.

    flow_rate is only meaningful when command == "SET_FLOW"
    and must be in the range [0.0, 1.0].

    This dataclass carries only semantic control intent.
    It has no knowledge of sockets, the Gateway, or the
    Valve Node protocol.
    """

    zone_id: int
    command: Command
    flow_rate: Optional[float] = None

    def __post_init__(self) -> None:
        if self.command == "SET_FLOW":
            if self.flow_rate is None:
                raise ValueError(
                    f"Zone {self.zone_id}: SET_FLOW requires flow_rate"
                )
            if not (0.0 <= self.flow_rate <= 1.0):
                raise ValueError(
                    f"Zone {self.zone_id}: flow_rate must be in [0.0, 1.0], "
                    f"got {self.flow_rate}"
                )
        elif self.flow_rate is not None:
            raise ValueError(
                f"Zone {self.zone_id}: flow_rate is only valid for SET_FLOW "
                f"(command={self.command})"
            )

    def to_dict(self) -> Dict:
        data = {"command": self.command}
        if self.flow_rate is not None:
            data["flow_rate"] = round(self.flow_rate, 3)
        return data

    @staticmethod
    def from_dict(zone_id: int, data: Dict) -> "ZoneAction":
        return ZoneAction(
            zone_id=zone_id,
            command=data["command"],
            flow_rate=data.get("flow_rate"),
        )


# ============================================================
# Action Metadata
# ============================================================

@dataclass
class ActionMetadata:
    """
    Metadata about a single published control decision.

    Kept minimal on purpose: only step + timestamp for now.
    No action_id / UUID is introduced until retries,
    acknowledgements, or distributed execution actually
    require one.
    """

    step: int
    timestamp: float
    schema_version: str = ACTION_SCHEMA_VERSION

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "ActionMetadata":
        return cls(
            step=data["step"],
            timestamp=data["timestamp"],
            schema_version=data.get("schema_version", ACTION_SCHEMA_VERSION),
        )


# ============================================================
# Farm Action
# ============================================================

@dataclass
class FarmAction:
    """
    Complete set of irrigation decisions for one control step,
    across all zones.

    This is the control-side counterpart to FarmSnapshot.
    """

    metadata: ActionMetadata
    zone_actions: Dict[int, ZoneAction] = field(default_factory=dict)

    def get_zone(self, zone_id: int) -> Optional[ZoneAction]:
        return self.zone_actions.get(zone_id)

    def to_dict(self) -> Dict:
        return {
            "metadata": self.metadata.to_dict(),
            "actions": {
                str(zone_id): action.to_dict()
                for zone_id, action in self.zone_actions.items()
            },
        }

    @classmethod
    def from_dict(cls, data: Dict) -> "FarmAction":
        metadata = ActionMetadata.from_dict(data["metadata"])

        zone_actions = {
            int(zone_str): ZoneAction.from_dict(int(zone_str), action_data)
            for zone_str, action_data in data.get("actions", {}).items()
        }

        return cls(metadata=metadata, zone_actions=zone_actions)


# ============================================================
# Action Factory
# ============================================================

def create_action(
    step: int,
    zone_actions: Dict[int, ZoneAction],
) -> FarmAction:
    """
    Convenience helper used by ActionBuilder.

    Mirrors create_snapshot() on the observation side.
    """

    metadata = ActionMetadata(
        step=step,
        timestamp=time.time(),
    )

    return FarmAction(
        metadata=metadata,
        zone_actions=zone_actions,
    )
