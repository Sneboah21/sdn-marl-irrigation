"""
state_store.py

Defines the abstract interface for exchanging farm state between the
RL Environment and the SDN layer.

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

from integration.contracts import FarmSnapshot, ZoneState


class ZoneStateStore(ABC):
    """
    Abstract storage backend.

    A ZoneStateStore is responsible for storing and retrieving
    FarmSnapshots.

    It does NOT know:

        - Mininet
        - RL
        - Gateway
        - Sensors

    It only stores data.
    """

    @abstractmethod
    def publish(self, snapshot: FarmSnapshot) -> None:
        """
        Publish a complete farm snapshot.

        Called by the RL side.
        """
        raise NotImplementedError

    @abstractmethod
    def read_snapshot(self) -> Optional[FarmSnapshot]:
        """
        Read the latest farm snapshot.

        Returns
        -------
        FarmSnapshot
            Latest available snapshot.

        None
            If no snapshot exists yet.
        """
        raise NotImplementedError

    @abstractmethod
    def read_zone(self, zone_id: int) -> Optional[ZoneState]:
        """
        Read the latest state of a single zone.

        Parameters
        ----------
        zone_id
            SDN Zone ID (1-based)

        Returns
        -------
        ZoneState
            Latest state of that zone.

        None
            If unavailable.
        """
        raise NotImplementedError

    @abstractmethod
    def exists(self) -> bool:
        """
        Returns True if the backend currently
        contains a valid snapshot.
        """
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        """
        Remove any stored snapshot.

        Mainly useful when resetting experiments.
        """
        raise NotImplementedError