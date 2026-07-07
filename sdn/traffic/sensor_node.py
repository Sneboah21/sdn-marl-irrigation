#!/usr/bin/env python3
"""Sensor Node (one physical IoT node per zone)."""
import socket
import time
import random
import sys
import logging
from traffic.common import send_msg, recv_msg
from traffic.traffic_config import (
    GW_IP, SENSOR_PORT, SENSOR_INTERVAL, FIELD_TRAFFIC_TYPE,
    FIELD_TIMESTAMP, TRAFFIC_ROUTINE,
)

logging.basicConfig(level=logging.INFO, format='[SN%(zone)s %(asctime)s] %(message)s', datefmt='%H:%M:%S')

_moisture = random.uniform(0.30, 0.70)
_temperature = random.uniform(22.0, 35.0)
_humidity = random.uniform(40.0, 80.0)


def generate_sensor_reading(zone: int) -> dict:
    # TODO:
    # Replace synthetic sensor generation with values
    # supplied by the Sensor Agent / RL Environment.
    global _moisture, _temperature, _humidity
    _moisture = max(0.0, min(1.0, _moisture + random.uniform(-0.02, 0.02)))
    _temperature = max(15.0, min(45.0, _temperature + random.uniform(-0.3, 0.3)))
    _humidity = max(20.0, min(95.0, _humidity + random.uniform(-1.0, 1.0)))
    return {
        'node_type': 'sensor',
        'traffic_type': 'routine',
        'zone': zone,
        'soil_moisture': round(_moisture, 3),
        'soil_temperature': round(_temperature, 2),
        'humidity': round(_humidity, 2),
        FIELD_TIMESTAMP: time.time(),
        FIELD_TRAFFIC_TYPE: TRAFFIC_ROUTINE,
    }


def get_current_sensor_payload(zone: int) -> dict:
    """Replaceable boundary for future RL-backed sensor injection.

    TODO: Later this function should accept or fetch real state values coming
    from the RL environment instead of calling generate_sensor_reading().
    """
    return generate_sensor_reading(zone)


if __name__ == '__main__':
    zone = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    log = logging.LoggerAdapter(logging.getLogger('sensor_node'), {'zone': zone})
    log.info('Sensor Node started GW=%s:%d interval=%.1fs', GW_IP, SENSOR_PORT, SENSOR_INTERVAL)
    while True:
        reading = get_current_sensor_payload(zone)
        try:
            with socket.create_connection((GW_IP, SENSOR_PORT), timeout=4) as s:
                send_msg(s, reading)
                ack = recv_msg(s)
                if ack and ack.get('status') == 'ok':
                    log.info('sent moisture=%.3f temp=%.2f humidity=%.2f ✓',
                             reading['soil_moisture'], reading['soil_temperature'], reading['humidity'])
                else:
                    log.warning('unexpected ack: %s', ack)
        except ConnectionRefusedError:
            log.warning('GW not ready yet, retrying...')
        except Exception as e:
            log.warning('send error: %s', e)
        time.sleep(SENSOR_INTERVAL)
