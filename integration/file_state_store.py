# """
# file_state_store.py

# Concrete implementation of ZoneStateStore using
# an atomic JSON file.

# This backend is intended for a single-machine setup
# where the RL environment and SDN layer run on the
# same system.

# The rest of the project should never depend on this
# implementation directly. It should only depend on
# ZoneStateStore.
# """

# from __future__ import annotations

# import json
# import os
# import tempfile
# from typing import Optional

# from integration.contracts import FarmSnapshot, ZoneState
# from integration.state_store import ZoneStateStore


# class FileZoneStateStore(ZoneStateStore):
#     """
#     Stores the latest FarmSnapshot inside a JSON file.

#     Writes are atomic:

#         write temp file
#               ↓
#         flush + fsync
#               ↓
#         os.replace()

#     so readers never observe a partially-written file.
#     """

#     def __init__(self, snapshot_path: str):
#         self.snapshot_path = snapshot_path

#     # --------------------------------------------------------
#     # Publish Snapshot
#     # --------------------------------------------------------

#     def publish(self, snapshot: FarmSnapshot) -> None:
#         """
#         Atomically write the latest farm snapshot.
#         """

#         directory = os.path.dirname(self.snapshot_path)

#         if directory:
#             os.makedirs(directory, exist_ok=True)

#         data = snapshot.to_dict()

#         fd, temp_path = tempfile.mkstemp(dir=directory if directory else None)

#         try:
#             with os.fdopen(fd, "w") as f:
#                 json.dump(data, f, indent=4)

#                 f.flush()
#                 os.fsync(f.fileno())

#             # Atomic replace
#             os.replace(temp_path, self.snapshot_path)

#         finally:
#             if os.path.exists(temp_path):
#                 os.remove(temp_path)

#     # --------------------------------------------------------
#     # Read Snapshot
#     # --------------------------------------------------------

#     def read_snapshot(self) -> Optional[FarmSnapshot]:
#         """
#         Load the latest FarmSnapshot from disk.

#         Returns
#         -------
#         FarmSnapshot
#             Latest snapshot.

#         None
#             If no snapshot exists.
#         """

#         if not self.exists():
#             return None

#         with open(self.snapshot_path, "r") as f:
#             data = json.load(f)

#         return FarmSnapshot.from_dict(data)

#     # --------------------------------------------------------
#     # Read Single Zone
#     # --------------------------------------------------------

#     def read_zone(self, zone_id: int) -> Optional[ZoneState]:
#         """
#         Return the latest state for a single zone.
#         """

#         snapshot = self.read_snapshot()

#         if snapshot is None:
#             return None

#         return snapshot.zones.get(zone_id)

#     # --------------------------------------------------------
#     # Check Existence
#     # --------------------------------------------------------

#     def exists(self) -> bool:
#         """
#         Returns True if a snapshot currently exists.
#         """

#         return os.path.isfile(self.snapshot_path)

#     # --------------------------------------------------------
#     # Clear Snapshot
#     # --------------------------------------------------------

#     def clear(self) -> None:
#         """
#         Delete the stored snapshot.
#         """

#         if self.exists():
#             os.remove(self.snapshot_path)




"""
file_state_store.py

Concrete implementation of ZoneStateStore using
an atomic JSON file.

This backend is intended for a single-machine setup
where the RL environment and SDN layer run on the
same system.

The rest of the project should never depend on this
implementation directly. It should only depend on
ZoneStateStore.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Optional

from integration.contracts import (
    FarmSnapshot,
    ZoneState,
)

from integration.state_store import ZoneStateStore


class FileZoneStateStore(ZoneStateStore):
    """
    File-backed implementation of ZoneStateStore.

    The latest FarmSnapshot is stored as a single JSON file.

    Writes are atomic:

        write temp file
             ↓
        flush + fsync
             ↓
        os.replace()

    so readers never observe partially-written JSON.
    """

    def __init__(self, snapshot_path: str):

        self.snapshot_path = snapshot_path

    # =====================================================
    # Publish
    # =====================================================

    def publish(self, snapshot: FarmSnapshot) -> None:
        """
        Persist the latest FarmSnapshot atomically.
        """

        directory = os.path.dirname(self.snapshot_path)

        if directory:
            os.makedirs(directory, exist_ok=True)

        data = snapshot.to_dict()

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
                self.snapshot_path,
            )

        finally:

            if os.path.exists(temp_path):
                os.remove(temp_path)

    # =====================================================
    # Read Entire Snapshot
    # =====================================================

    def read_snapshot(self) -> Optional[FarmSnapshot]:
        """
        Read the latest FarmSnapshot.

        Returns
        -------
        FarmSnapshot
            Latest snapshot.

        None
            If no snapshot exists.
        """

        if not self.exists():
            return None

        try:

            with open(
                self.snapshot_path,
                "r",
            ) as f:

                data = json.load(f)

            return FarmSnapshot.from_dict(data)

        except (
            OSError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
        ):

            #
            # If the snapshot cannot be parsed,
            # treat it as unavailable.
            #
            return None

    # =====================================================
    # Read One Zone
    # =====================================================

    def read_zone(
        self,
        zone_id: int,
    ) -> Optional[ZoneState]:
        """
        Return the latest state for a single zone.

        Parameters
        ----------
        zone_id
            Network zone ID (1..N).

        Returns
        -------
        ZoneState
            Latest zone state.

        None
            If no snapshot or zone exists.
        """

        snapshot = self.read_snapshot()

        if snapshot is None:
            return None

        return snapshot.zones.get(zone_id)

    # =====================================================
    # Snapshot Availability
    # =====================================================

    def snapshot_available(self) -> bool:
        """
        Returns True if a readable snapshot exists.
        """

        return self.read_snapshot() is not None

    # =====================================================
    # Exists
    # =====================================================

    def exists(self) -> bool:
        """
        Returns True if the snapshot file exists.
        """

        return os.path.isfile(
            self.snapshot_path
        )

    # =====================================================
    # Clear
    # =====================================================

    def clear(self) -> None:
        """
        Delete the stored snapshot.
        """

        if self.exists():
            os.remove(
                self.snapshot_path
            )