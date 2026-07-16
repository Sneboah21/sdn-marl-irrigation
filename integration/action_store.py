"""
action_store.py

Defines the abstract interface for exchanging irrigation actions between
the RL Environment and the SDN layer.

The rest of the project should depend ONLY on this interface.

Concrete implementations may use:

- JSON files
- Redis
- ZeroMQ
- Shared Memory
- REST API
- Database

without requiring changes elsewhere.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from integration.contracts import (
    FarmAction,
    ZoneAction,
)


class ActionStore(ABC):
    """
    Abstract storage backend.

    An ActionStore is responsible for storing and retrieving
    FarmActions.

    It does NOT know:

        - Mininet
        - RL algorithms
        - Gateway
        - Valve Nodes

    It only stores data.
    """

    @abstractmethod
    def publish(self, action: FarmAction) -> None:
        """
        Publish a complete farm action.

        Called by the RL side.
        """
        raise NotImplementedError

    @abstractmethod
    def read_action(self) -> Optional[FarmAction]:
        """
        Read the latest farm action.

        Returns
        -------
        FarmAction
            Latest available action.

        None
            If no action exists yet.
        """
        raise NotImplementedError

    @abstractmethod
    def read_zone_action(
        self,
        zone_id: int,
    ) -> Optional[ZoneAction]:
        """
        Read the latest action for a single zone.

        Parameters
        ----------
        zone_id
            SDN Zone ID (1-based)

        Returns
        -------
        ZoneAction
            Latest action for that zone.

        None
            If unavailable.
        """
        raise NotImplementedError

    @abstractmethod
    def exists(self) -> bool:
        """
        Returns True if the backend currently
        contains a valid action.
        """
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        """
        Remove any stored action.

        Mainly useful when resetting experiments.
        """
        raise NotImplementedError