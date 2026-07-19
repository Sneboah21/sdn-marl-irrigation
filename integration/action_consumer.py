"""
action_consumer.py

Action-side counterpart to EnvStatePublisher.

Where EnvStatePublisher hides FileZoneStateStore from the RL
environment on the observation side, ActionConsumer hides
ActionStateStore from the Gateway on the action side.

Observation side:
    Environment -> EnvStatePublisher -> FileZoneStateStore

Action side:
    ActionStateStore -> ActionConsumer -> Gateway

This module performs NO transformation, NO validation, and has NO
knowledge of sockets, valve IPs, or traffic_config. It only exposes
FarmAction / ZoneAction objects that ActionStateStore already
persisted.
"""

from __future__ import annotations

import logging
from typing import Optional

from integration.action_state_store import ActionStateStore
from integration.contracts import FarmAction, ZoneAction
from integration.integration_config import ACTION_PATH

log = logging.getLogger(__name__)


class ActionConsumer:
    """
    Read-only facade over ActionStateStore.

    The Gateway should never instantiate ActionStateStore directly.
    It should only interact with ActionConsumer, which hides the
    storage details (file path, atomic reads, error handling) behind
    a small, stable API.
    """

    def __init__(
        self,
        store: Optional[ActionStateStore] = None,
    ) -> None:
        self._store = (
            store
            if store is not None
            else ActionStateStore(ACTION_PATH)
        )

    def read_action(self) -> Optional[FarmAction]:
        """
        Return the latest FarmAction, or None if no action is
        available yet.
        """
        action = self._store.read_action()

        if action is None:
            log.debug("No action available in the action store.")
            return None

        log.info(
            "Loaded action step=%d zones=%d",
            action.metadata.step,
            len(action.zone_actions),
        )

        return action

    def read_zone_action(
        self,
        zone_id: int,
    ) -> Optional[ZoneAction]:
        """
        Return the ZoneAction for a single zone, or None if no
        action exists for that zone (or no action exists at all).
        """
        return self._store.read_zone_action(zone_id)

    def action_available(self) -> bool:
        """
        Return True if a readable action currently exists.
        """
        return self._store.action_available()

    def clear(self) -> None:
        """
        Delegate to the store to clear the persisted action.
        """
        self._store.clear()
