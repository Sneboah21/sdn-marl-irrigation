"""
action_publisher.py

Publishes irrigation control actions from the RL environment into the
integration layer.

This module is intentionally action-side only. It does not depend on:

- Mininet
- Ryu
- Sensor nodes
- Gateway
- Prometheus
- Grafana
- Socket communication
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Optional

from integration.action_builder import (
    ActionBuilder,
    NormalizedZoneDecision,
)
from integration.action_store import ActionStore
from integration.action_state_store import ActionStateStore
from integration.contracts import FarmAction
from integration.integration_config import ACTION_PATH


log = logging.getLogger(__name__)


class ActionPublisher:
    """
    Publishes semantic irrigation actions into an ActionStore.

    This is the primary entry point used by the RL side of the
    integration layer.
    """

    def __init__(
        self,
        store: Optional[ActionStore] = None,
        builder: Optional[ActionBuilder] = None,
    ) -> None:
        self.builder = builder or ActionBuilder()
        self.store = store or ActionStateStore(ACTION_PATH)
        self.publish_count = 0

    # =====================================================
    # Build
    # =====================================================

    def build(
        self,
        step: int,
        zone_decisions: Mapping[int, NormalizedZoneDecision],
    ) -> FarmAction:
        """
        Build a FarmAction from normalized semantic zone decisions.
        """

        return self.builder.build(
            step=step,
            zone_decisions=zone_decisions,
        )

    # =====================================================
    # Publish
    # =====================================================

    def publish(
        self,
        step: int,
        zone_decisions: Mapping[int, NormalizedZoneDecision],
    ) -> FarmAction:
        """
        Build and publish a single FarmAction.
        """

        action = self.build(
            step=step,
            zone_decisions=zone_decisions,
        )

        self.store.publish(action)
        self.publish_count += 1

        log.info(
            "Published action #%d step=%d zones=%s",
            self.publish_count,
            action.metadata.step,
            sorted(action.zone_actions),
        )

        return action