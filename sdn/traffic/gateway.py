#!/usr/bin/env python3
"""
Farm Gateway.
- Listens for routine sensor data.
- Listens for background weather data.
- Listens for background bulk uploads.
- Forwards event summaries to monitor.
- Periodically sends critical valve commands.
"""
import socket
import threading
import time

import sys
import logging
from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import (
    SENSOR_PORT, WEATHER_PORT, BACKGROUND_PORT, MON_IP, MONITOR_PORT,
    VALVE_PORT, GATEWAY_STARTUP_DELAY, VALVE_COMMAND_INTERVAL,
    FIELD_TRAFFIC_TYPE, TRAFFIC_CRITICAL, valve_ip,
)

from integration.action_consumer import ActionConsumer
from integration.contracts import ZoneAction

logging.basicConfig(level=logging.INFO, format='[GW %(asctime)s] %(message)s', datefmt='%H:%M:%S')
log = logging.getLogger('gateway')

zone_data = {}
weather = {}
background_events = []
state_lock = threading.Lock()

action_consumer = ActionConsumer()

def forward_to_monitor(event: dict):
    try:
        with socket.create_connection((MON_IP, MONITOR_PORT), timeout=2) as s:
            send_msg(s, event)
    except Exception:
        pass


def _store_sensor_reading(msg: dict):
    zone = msg.get('zone', '?')
    with state_lock:
        zone_data[zone] = msg
    log.info('SENSOR zone=%s moisture=%.2f temp=%.1f humidity=%.1f',
             zone, msg.get('soil_moisture', 0), msg.get('soil_temperature', 0), msg.get('humidity', 0))
    return zone


def _store_weather_reading(msg: dict):
    with state_lock:
        weather.update(msg)
    log.info('WEATHER temp=%.1f humidity=%.1f wind=%.1f',
             msg.get('temperature', 0), msg.get('humidity', 0), msg.get('wind', 0))


def _store_background_upload(msg: dict):
    with state_lock:
        background_events.append(msg)
        if len(background_events) > 100:
            del background_events[:50]
    log.info('BACKGROUND source=%s bytes=%s batch=%s',
             msg.get('source', 'unknown'), msg.get('payload_bytes', 0), msg.get('batch_id', '?'))


def handle_sensor_client(conn, addr):
    try:
        msg = recv_msg(conn)
        if msg:
            zone = _store_sensor_reading(msg)
            send_msg(conn, {'status': 'ok', 'zone': zone})
            forward_to_monitor({'source': 'sensor', 'data': msg})
    except Exception as e:
        log.warning('Sensor handler error: %s', e)
    finally:
        conn.close()


def sensor_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', SENSOR_PORT))
    srv.listen(16)
    log.info('Sensor listener ready on :%d', SENSOR_PORT)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_sensor_client, args=(conn, addr), daemon=True).start()


def handle_weather_client(conn, addr):
    try:
        msg = recv_msg(conn)
        if msg:
            _store_weather_reading(msg)
            send_msg(conn, {'status': 'ok'})
            forward_to_monitor({'source': 'weather', 'data': msg})
    except Exception as e:
        log.warning('Weather handler error: %s', e)
    finally:
        conn.close()


def weather_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', WEATHER_PORT))
    srv.listen(4)
    log.info('Weather listener ready on :%d', WEATHER_PORT)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_weather_client, args=(conn, addr), daemon=True).start()


def handle_background_client(conn, addr):
    try:
        msg = recv_msg(conn)
        if msg:
            _store_background_upload(msg)
            send_msg(conn, {'status': 'ok'})
            forward_to_monitor({'source': 'background', 'data': msg})
    except Exception as e:
        log.warning('Background handler error: %s', e)
    finally:
        conn.close()


def background_server():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', BACKGROUND_PORT))
    srv.listen(16)
    log.info('Background listener ready on :%d', BACKGROUND_PORT)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_background_client, args=(conn, addr), daemon=True).start()


def build_gateway_payload(zone_action: ZoneAction) -> dict:
    """
    Convert a semantic ZoneAction into the payload expected by
    the valve-node socket protocol.
    """
    payload = {
        "node_type": "gateway",
        FIELD_TRAFFIC_TYPE: TRAFFIC_CRITICAL,
        "command": zone_action.command,
        "zone": zone_action.zone_id,
    }

    if zone_action.flow_rate is not None:
        payload["flow_rate"] = zone_action.flow_rate

    return payload

def send_valve_command(zone: int, payload: dict):
    try:
        log.info(
            "Connecting to valve zone=%d (%s)",
            zone,
            valve_ip(zone),
        )
        with socket.create_connection((valve_ip(zone), VALVE_PORT), timeout=3) as s:
            send_msg(s, payload)
            log.info(
                "Sent payload to zone %d: %s",
                zone,
                payload,
            )
            ack = recv_msg(s)
            if ack is None:
                log.warning(
                    "Valve %d closed connection without ACK",
                    zone,
                )
            elif ack:
                log.info('VALVE CMD zone=%d cmd=%s ack=%s', zone, payload.get('command'), ack.get('status'))
    except Exception as e:
        log.warning('Valve zone=%d unreachable: %s', zone, e)


def valve_command_loop(num_zones: int, interval: float = VALVE_COMMAND_INTERVAL):
    time.sleep(GATEWAY_STARTUP_DELAY)
    last_step = -1
    while True:
        try:
            farm_action = action_consumer.read_action()
            if farm_action is None:
                time.sleep(interval)
                continue
            
            if farm_action.metadata.step == last_step:
                log.info(
                    "Skipping FarmAction step=%d (already applied)",
                    farm_action.metadata.step,
                )
                time.sleep(interval)
                continue

            log.info(
                "Applying FarmAction step=%d (%d zones)",
                farm_action.metadata.step,
                len(farm_action.zone_actions),
            )
            for zone_action in farm_action.zone_actions.values():
                log.info(
                    "Applying actions for zones: %s",
                    sorted(farm_action.zone_actions.keys()),
                )
                if not (1 <= zone_action.zone_id <= num_zones):
                    log.warning(
                        "Ignoring action for invalid zone %d",
                        zone_action.zone_id,
                    )
                    continue
                if zone_action.flow_rate is None:
                    log.info(
                        "Zone %d -> %s",
                        zone_action.zone_id,
                        zone_action.command,
                    )
                else:
                    log.info(
                        "Zone %d -> %s %.2f",
                        zone_action.zone_id,
                        zone_action.command,
                        zone_action.flow_rate,
                    )
                payload = build_gateway_payload(zone_action)
                send_valve_command(zone_action.zone_id, payload)
            last_step = farm_action.metadata.step
            time.sleep(interval)
        except Exception:
            log.exception("Unexpected error inside valve_command_loop")
            time.sleep(interval)

if __name__ == '__main__':
    num_zones = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    threading.Thread(target=sensor_server, daemon=True).start()
    threading.Thread(target=weather_server, daemon=True).start()
    threading.Thread(target=background_server, daemon=True).start()
    threading.Thread(target=valve_command_loop, args=(num_zones,), daemon=True).start()
    log.info('Farm Gateway running (zones=%d)', num_zones)
    while True:
        time.sleep(60)
