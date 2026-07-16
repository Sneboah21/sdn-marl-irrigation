"""
action_state_store.py

Concrete implementation of ActionStore using
an atomic JSON file.

This backend is intended for a single-machine setup
where the RL environment and SDN layer run on the
same system.

The rest of the project should never depend on this
implementation directly. It should only depend on
ActionStore.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Optional

from integration.action_store import ActionStore
from integration.contracts import (
    FarmAction,
    ZoneAction,
)


class ActionStateStore(ActionStore):
    """
    File-backed implementation of ActionStore.

    The latest FarmAction is stored as a single JSON file.

    Writes are atomic:

        write temp file
             ↓
        flush + fsync
             ↓
        os.replace()

    so readers never observe partially-written JSON.
    """

    def __init__(self, action_path: str | Path):
        self.action_path = str(action_path)

    # =====================================================
    # Publish
    # =====================================================

    def publish(self, action: FarmAction) -> None:
        """
        Persist the latest FarmAction atomically.
        """

        directory = os.path.dirname(self.action_path)

        if directory:
            os.makedirs(directory, exist_ok=True)

        data = action.to_dict()

        fd, temp_path = tempfile.mkstemp(
            dir=directory if directory else None
        )

        try:

            with os.fdopen(fd, "w") as f:

                json.dump(
                    data,
                    f,
                    indent=4,
                )

                f.flush()
                os.fsync(f.fileno())

            #
            # Atomic replacement.
            #
            os.replace(
                temp_path,
                self.action_path,
            )

        finally:

            if os.path.exists(temp_path):
                os.remove(temp_path)

    # =====================================================
    # Read Entire Action
    # =====================================================

    def read_action(self) -> Optional[FarmAction]:
        """
        Read the latest FarmAction.

        Returns
        -------
        FarmAction
            Latest action.

        None
            If no action exists.
        """

        if not self.exists():
            return None

        try:

            with open(
                self.action_path,
                "r",
            ) as f:

                data = json.load(f)

            return FarmAction.from_dict(data)

        except (
            OSError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ):

            #
            # If the action cannot be parsed,
            # treat it as unavailable.
            #
            return None

    # =====================================================
    # Read One Zone Action
    # =====================================================

    def read_zone_action(
        self,
        zone_id: int,
    ) -> Optional[ZoneAction]:
        """
        Return the latest action for a single zone.

        Parameters
        ----------
        zone_id
            Network zone ID (1..N).

        Returns
        -------
        ZoneAction
            Latest zone action.

        None
            If no action or zone exists.
        """

        action = self.read_action()

        if action is None:
            return None

        return action.zone_actions.get(zone_id)

    # =====================================================
    # Action Availability
    # =====================================================

    def action_available(self) -> bool:
        """
        Returns True if a readable action exists.
        """

        return self.read_action() is not None

    # =====================================================
    # Exists
    # =====================================================

    def exists(self) -> bool:
        """
        Returns True if the action file exists.
        """

        return os.path.isfile(
            self.action_path
        )

    # =====================================================
    # Clear
    # =====================================================

    def clear(self) -> None:
        """
        Delete the stored action.
        """

        if self.exists():
            os.remove(
                self.action_path
            )