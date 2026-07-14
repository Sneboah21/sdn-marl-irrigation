#!/usr/bin/env python3
"""Monitoring Server."""
import socket
import time
import threading
import json
import logging
from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import MONITOR_PORT

logging.basicConfig(level=logging.INFO, format='[MON %(asctime)s] %(message)s', datefmt='%H:%M:%S')
log = logging.getLogger('monitor')
LOG_FILE = '/tmp/smart-agri-monitor.log'
_log_lock = threading.Lock()


def write_log(entry: dict):
    line = json.dumps(entry) + "\n"
    with _log_lock:
        with open(LOG_FILE, 'a') as f:
            f.write(line)


def handle_client(conn, addr):
    try:
        msg = recv_msg(conn)
        if msg:
            source = msg.get('source', 'unknown')
            data = msg.get('data', {})
            if source == 'sensor':
                log.info('SENSOR zone=%-2s moisture=%.3f temp=%.2f humidity=%.2f',
                         data.get('zone', '?'), data.get('soil_moisture', 0),
                         data.get('soil_temperature', 0), data.get('humidity', 0))
            elif source == 'weather':
                log.info('WEATHER temp=%.1f humidity=%.1f wind=%.1f',
                         data.get('temperature', 0), data.get('humidity', 0), data.get('wind', 0))
            elif source == 'background':
                log.info('BACKGROUND source=%s bytes=%s batch=%s',
                         data.get('source', 'unknown'), data.get('payload_bytes', 0), data.get('batch_id', '?'))
            else:
                log.info('EVENT source=%s %s', source, json.dumps(data))
            write_log({'ts': time.time(), 'source': source, 'data': data})
            send_msg(conn, {'status': 'logged'})
    except Exception as e:
        log.warning('handler error: %s', e)
    finally:
        conn.close()


if __name__ == '__main__':
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', MONITOR_PORT))
    srv.listen(32)
    log.info('Monitoring Server listening on :%d log -> %s', MONITOR_PORT, LOG_FILE)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_client, args=(conn, addr), daemon=True).start()
