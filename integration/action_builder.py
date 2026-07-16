"""
action_builder.py

Builds semantic irrigation actions for the integration layer.

This module is intentionally simple and stateless:

- it accepts already-normalized per-zone decisions
- it converts them into ZoneAction objects
- it returns a FarmAction via create_action()

It does NOT decode raw policy outputs, action indices,
or algorithm-specific action spaces.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeAlias
from integration.contracts import FarmAction, ZoneAction, create_action


# NormalizedZoneDecision = Mapping[str, Any] | ZoneAction

NormalizedZoneDecision: TypeAlias = Mapping[str, Any] | ZoneAction


class ActionBuilder:
    """
    Convert normalized semantic per-zone decisions into a FarmAction.

    The ActionBuilder performs no policy-specific decoding and is purely
    responsible for constructing integration-layer contracts.
    """

    def build(
        self,
        step: int,
        zone_decisions: Mapping[int, NormalizedZoneDecision],
    ) -> FarmAction:
        """
        Build a FarmAction for one control step.

        Parameters
        ----------
        step
            Environment/control step number.
        zone_decisions
            Already-normalized semantic decisions keyed by network zone ID.
            Each value must be either a ZoneAction or a mapping compatible
            with ZoneAction construction, such as:

                {"command": "OPEN"}
                {"command": "SET_FLOW", "flow_rate": 0.45}
        """
        zone_actions = {
            int(zone): self._build_zone_action(int(zone), decision)
            for zone, decision in zone_decisions.items()
        }
        return create_action(step=step, zone_actions=zone_actions)

    def _build_zone_action(
        self,
        zone: int,
        decision: NormalizedZoneDecision,
    ) -> ZoneAction:
        #
        # Already constructed by the caller.
        #
        if isinstance(decision, ZoneAction):
            if decision.zone_id != zone:
                raise ValueError(
                    f"Zone decision key {zone} does not match ZoneAction.zone_id "
                    f"{decision.zone_id}"
                )
            return decision

        if not isinstance(decision, Mapping):
            raise TypeError(
                f"Zone {zone}: expected ZoneAction or mapping, "
                f"got {type(decision)!r}"
            )
        #
        # Build the semantic action from a normalized mapping.
        #
        try:
            command = decision["command"]
        except KeyError as exc:
            raise ValueError(
                f"Zone {zone}: missing required field 'command'"
            ) from exc

        return ZoneAction(
            zone_id=zone,
            command=command,
            flow_rate=decision.get("flow_rate"),
        )
