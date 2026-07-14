# #!/usr/bin/env python3
# """Sensor Node (one physical IoT node per zone)."""
# import socket
# import time
# import random
# import sys
# import logging
# from sdn.traffic.common import send_msg, recv_msg
# from sdn.traffic.traffic_config import (
#     GW_IP, SENSOR_PORT, SENSOR_INTERVAL, FIELD_TRAFFIC_TYPE,
#     FIELD_TIMESTAMP, TRAFFIC_ROUTINE,
# )

# logging.basicConfig(level=logging.INFO, format='[SN%(zone)s %(asctime)s] %(message)s', datefmt='%H:%M:%S')

# _moisture = random.uniform(0.30, 0.70)
# _temperature = random.uniform(22.0, 35.0)
# _humidity = random.uniform(40.0, 80.0)


# def generate_sensor_reading(zone: int) -> dict:
#     # TODO:
#     # Replace synthetic sensor generation with values
#     # supplied by the Sensor Agent / RL Environment.
#     global _moisture, _temperature, _humidity
#     _moisture = max(0.0, min(1.0, _moisture + random.uniform(-0.02, 0.02)))
#     _temperature = max(15.0, min(45.0, _temperature + random.uniform(-0.3, 0.3)))
#     _humidity = max(20.0, min(95.0, _humidity + random.uniform(-1.0, 1.0)))
#     return {
#         'node_type': 'sensor',
#         'traffic_type': 'routine',
#         'zone': zone,
#         'soil_moisture': round(_moisture, 3),
#         'soil_temperature': round(_temperature, 2),
#         'humidity': round(_humidity, 2),
#         FIELD_TIMESTAMP: time.time(),
#         FIELD_TRAFFIC_TYPE: TRAFFIC_ROUTINE,
#     }


# def get_current_sensor_payload(zone: int) -> dict:
#     """Replaceable boundary for future RL-backed sensor injection.

#     TODO: Later this function should accept or fetch real state values coming
#     from the RL environment instead of calling generate_sensor_reading().
#     """
#     return generate_sensor_reading(zone)


# if __name__ == '__main__':
#     zone = int(sys.argv[1]) if len(sys.argv) > 1 else 1
#     log = logging.LoggerAdapter(logging.getLogger('sensor_node'), {'zone': zone})
#     log.info('Sensor Node started GW=%s:%d interval=%.1fs', GW_IP, SENSOR_PORT, SENSOR_INTERVAL)
#     while True:
#         reading = get_current_sensor_payload(zone)
#         try:
#             with socket.create_connection((GW_IP, SENSOR_PORT), timeout=4) as s:
#                 send_msg(s, reading)
#                 ack = recv_msg(s)
#                 if ack and ack.get('status') == 'ok':
#                     log.info('sent moisture=%.3f temp=%.2f humidity=%.2f ✓',
#                              reading['soil_moisture'], reading['soil_temperature'], reading['humidity'])
#                 else:
#                     log.warning('unexpected ack: %s', ack)
#         except ConnectionRefusedError:
#             log.warning('GW not ready yet, retrying...')
#         except Exception as e:
#             log.warning('send error: %s', e)
#         time.sleep(SENSOR_INTERVAL)


#!/usr/bin/env python3
"""
Sensor Node (one physical IoT node per zone).

This node no longer generates synthetic sensor values.

Instead it reads the latest state for its assigned zone
from the integration snapshot published by the RL
environment and forwards that information to the Gateway.

Architecture
------------
PrecisionAgricultureMARLEnv
            │
            ▼
    SnapshotBuilder
            │
            ▼
    EnvStatePublisher
            │
            ▼
    farm_snapshot.json
            │
            ▼
    FileZoneStateStore
            │
            ▼
      Sensor Node
            │
            ▼
        Gateway
            │
            ▼
         Valve

Design constraints
------------------
- Never import the RL environment.
- Never import SnapshotBuilder.
- Never parse farm_snapshot.json directly.
- Only communicate with FileZoneStateStore.
"""

from __future__ import annotations

import logging
import socket
import sys
import time

from integration.file_state_store import FileZoneStateStore
from integration.integration_config import DEFAULT_SNAPSHOT_PATH

from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import (
    GW_IP,
    SENSOR_PORT,
    SENSOR_INTERVAL,
    FIELD_TIMESTAMP,
    FIELD_TRAFFIC_TYPE,
    TRAFFIC_ROUTINE,
)

logging.basicConfig(
    level=logging.INFO,
    format="[SN%(zone)s %(asctime)s] %(message)s",
    datefmt="%H:%M:%S",
)


class SensorNode:
    """
    Represents one physical IoT sensor deployed in one
    agricultural zone.
    """

    def __init__(
        self,
        zone: int,
        store: FileZoneStateStore | None = None,
    ):
        self.zone = zone

        # Allow dependency injection for testing.
        self.store = (
            store
            if store is not None
            else FileZoneStateStore(DEFAULT_SNAPSHOT_PATH)
        )

        self.log = logging.LoggerAdapter(
            logging.getLogger("sensor_node"),
            {"zone": zone},
        )

    # -----------------------------------------------------
    # Snapshot → Gateway packet
    # -----------------------------------------------------

    def get_current_sensor_payload(self) -> dict | None:
        """
        Read the latest RL-generated state for this zone
        and convert it into the existing gateway packet.

        Returns
        -------
        dict
            Gateway packet.

        None
            If no snapshot exists yet.
        """

        zone_state = self.store.read_zone(self.zone)
        self.log.info(
            "Snapshot -> moisture=%.3f temp=%.2f humidity=%.3f",
            zone_state.soil_moisture,
            zone_state.soil_temperature_c,
            zone_state.humidity_local,
        )

        if zone_state is None:
            return None

        return {
            "node_type": "sensor",
            "traffic_type": "routine",
            "zone": self.zone,

            "soil_moisture": round(
                zone_state.soil_moisture,
                3,
            ),

            "soil_temperature": round(
                zone_state.soil_temperature_c,
                2,
            ),

            #
            # Environment stores humidity as 0.0–1.0.
            # Gateway currently expects percentage.
            #
            "humidity": round(
                zone_state.humidity_local * 100.0,
                2,
            ),

            #
            # Timestamp when THIS packet is transmitted.
            #
            FIELD_TIMESTAMP: time.time(),

            FIELD_TRAFFIC_TYPE: TRAFFIC_ROUTINE,
        }

    # -----------------------------------------------------
    # Main Loop
    # -----------------------------------------------------

    def run(self) -> None:

        self.log.info(
            "Sensor Node started "
            "GW=%s:%d interval=%.1fs",
            GW_IP,
            SENSOR_PORT,
            SENSOR_INTERVAL,
        )

        while True:

            reading = self.get_current_sensor_payload()

            #
            # Publisher may not have produced the first
            # snapshot yet.
            #
            if reading is None:

                self.log.warning(
                    "No snapshot available yet. Waiting..."
                )

                time.sleep(SENSOR_INTERVAL)
                continue

            try:

                with socket.create_connection(
                    (GW_IP, SENSOR_PORT),
                    timeout=4,
                ) as sock:

                    send_msg(sock, reading)

                    ack = recv_msg(sock)

                    if ack and ack.get("status") == "ok":

                        self.log.info(
                            "sent moisture=%.3f "
                            "temp=%.2f "
                            "humidity=%.2f ✓",
                            reading["soil_moisture"],
                            reading["soil_temperature"],
                            reading["humidity"],
                        )

                    else:

                        self.log.warning(
                            "unexpected ack: %s",
                            ack,
                        )

            except ConnectionRefusedError:

                self.log.warning(
                    "Gateway not ready yet, retrying..."
                )

            except Exception as exc:

                self.log.warning(
                    "send error: %s",
                    exc,
                )

            time.sleep(SENSOR_INTERVAL)


def main() -> None:

    zone = (
        int(sys.argv[1])
        if len(sys.argv) > 1
        else 1
    )

    SensorNode(zone).run()


if __name__ == "__main__":
    main()