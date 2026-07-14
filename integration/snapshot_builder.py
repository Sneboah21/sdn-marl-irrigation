"""
snapshot_builder.py

Builds FarmSnapshot objects from the RL environment.

The builder is intentionally stateless.

Responsibilities
----------------
✓ Read the environment
✓ Convert it into integration dataclasses
✓ Return a FarmSnapshot

It must NOT:

✗ perform file I/O
✗ write JSON
✗ know about Mininet
✗ know about sockets
✗ publish snapshots
"""

from __future__ import annotations

import time
from typing import Dict

from integration.contracts import (
    FarmSnapshot,
    FarmMetadata,
)


class SnapshotBuilder:
    """
    Converts PrecisionAgricultureMARLEnv into a FarmSnapshot.
    """

    def __init__(self, env):
        self.env = env

    def build(self) -> FarmSnapshot:
        """
        Construct a complete farm snapshot from
        the current environment state.
        """

        # -------------------------------------------------
        # Single timestamp for the entire snapshot
        # -------------------------------------------------
        current_time = time.time()

        # -------------------------------------------------
        # Export global state
        # -------------------------------------------------
        weather = self.env.export_weather_state()

        network = self.env.export_network_state()

        # -------------------------------------------------
        # Export every zone using the SAME timestamp
        # -------------------------------------------------
        zones: Dict[int, object] = {}

        for zone_index in range(self.env.num_zones):

            zone = self.env.export_zone_state(
                zone_index=zone_index,
                timestamp=current_time,
            )

            zones[zone.zone_id] = zone

        # -------------------------------------------------
        # Snapshot metadata
        # -------------------------------------------------
        metadata = FarmMetadata(
            step=self.env.current_step,
            timestamp=current_time,
            farm_profile=(
                self.env.farm_profile.name
                if self.env.farm_profile is not None
                else "default"
            ),
        )

        # -------------------------------------------------
        # Return complete snapshot
        # -------------------------------------------------
        return FarmSnapshot(
            metadata=metadata,
            weather=weather,
            network=network,
            zones=zones,
        )