#!/usr/bin/env python3
"""Background traffic generator for Phase 2.2 load creation."""
import socket
import time
import os
import sys
import logging
from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import (
    GW_IP, BACKGROUND_PORT, BACKGROUND_INTERVAL, BACKGROUND_BULK_KB,
    FIELD_TRAFFIC_TYPE, FIELD_TIMESTAMP, TRAFFIC_BACKGROUND,
)

logging.basicConfig(level=logging.INFO, format='[BG %(asctime)s] %(message)s', datefmt='%H:%M:%S')
log = logging.getLogger('background_generator')


def build_background_payload(source_name: str, batch_id: int, bulk_kb: int) -> dict:
    blob = ('X' * (bulk_kb * 1024))
    return {
        'node_type': 'background_generator',
        'traffic_type': 'background',
        'source': source_name,
        'batch_id': batch_id,
        'payload_bytes': len(blob.encode()),
        'archive_type': 'bulk_sensor_history_transfer',
        'data': blob,
        FIELD_TIMESTAMP: time.time(),
        FIELD_TRAFFIC_TYPE: TRAFFIC_BACKGROUND,
    }


if __name__ == '__main__':
    source_name = sys.argv[1] if len(sys.argv) > 1 else 'bg1'
    interval = float(sys.argv[2]) if len(sys.argv) > 2 else BACKGROUND_INTERVAL
    bulk_kb = int(sys.argv[3]) if len(sys.argv) > 3 else BACKGROUND_BULK_KB
    batch_id = 0
    log.info('Background generator started GW=%s:%d interval=%.1fs bulk=%dKB', GW_IP, BACKGROUND_PORT, interval, bulk_kb)
    while True:
        batch_id += 1
        payload = build_background_payload(source_name, batch_id, bulk_kb)
        try:
            with socket.create_connection((GW_IP, BACKGROUND_PORT), timeout=5) as s:
                send_msg(s, payload)
                ack = recv_msg(s)
                if ack and ack.get('status') == 'ok':
                    log.info('sent background batch=%d bytes=%d ✓', batch_id, payload['payload_bytes'])
                else:
                    log.warning('unexpected ack: %s', ack)
        except Exception as e:
            log.warning('send error: %s', e)
        time.sleep(interval)
