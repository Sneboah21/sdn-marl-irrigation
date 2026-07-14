#!/usr/bin/env python3
"""Weather Station."""
import socket
import time
import random
import logging
from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import (
    GW_IP, WEATHER_PORT, WEATHER_INTERVAL, WEATHER_STARTUP_DELAY,
    FIELD_TRAFFIC_TYPE, FIELD_TIMESTAMP, TRAFFIC_BACKGROUND,
)

logging.basicConfig(level=logging.INFO, format='[WS %(asctime)s] %(message)s', datefmt='%H:%M:%S')
log = logging.getLogger('weather_station')

_temp = random.uniform(25.0, 38.0)
_humidity = random.uniform(40.0, 75.0)
_wind = random.uniform(0.0, 8.0)


def read_weather() -> dict:
    global _temp, _humidity, _wind
    _temp = max(10.0, min(48.0, _temp + random.uniform(-0.5, 0.5)))
    _humidity = max(20.0, min(95.0, _humidity + random.uniform(-2.0, 2.0)))
    _wind = max(0.0, min(20.0, _wind + random.uniform(-0.5, 0.5)))
    return {
        'node_type': 'weather_station',
        'traffic_type': 'background',
        'temperature': round(_temp, 2),
        'humidity': round(_humidity, 2),
        'wind': round(_wind, 2),
        FIELD_TIMESTAMP: time.time(),
        FIELD_TRAFFIC_TYPE: TRAFFIC_BACKGROUND,
    }


if __name__ == '__main__':
    log.info('Weather Station started GW=%s:%d interval=%.0fs', GW_IP, WEATHER_PORT, WEATHER_INTERVAL)
    time.sleep(WEATHER_STARTUP_DELAY)
    while True:
        reading = read_weather()
        try:
            with socket.create_connection((GW_IP, WEATHER_PORT), timeout=4) as s:
                send_msg(s, reading)
                ack = recv_msg(s)
                if ack and ack.get('status') == 'ok':
                    log.info('sent temp=%.1f humidity=%.1f wind=%.1f ✓',
                             reading['temperature'], reading['humidity'], reading['wind'])
                else:
                    log.warning('unexpected ack: %s', ack)
        except ConnectionRefusedError:
            log.warning('GW not ready, retrying...')
        except Exception as e:
            log.warning('send error: %s', e)
        time.sleep(WEATHER_INTERVAL)
