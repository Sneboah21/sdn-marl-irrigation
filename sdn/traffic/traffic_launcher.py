#!/usr/bin/env python3
"""Traffic launcher helper for agri_topology.py integration."""
import time
from pathlib import Path

from sdn.traffic.traffic_config import (
    BACKGROUND_BULK_KB,
    BACKGROUND_INTERVAL,
    LAUNCHER_GATEWAY_WAIT,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _launch(net, name: str, module_name: str, args: str, log_tag: str):
    host = net.getNodeByName(name)
    log_file = f'/tmp/agri-{log_tag}.log'
    arg_suffix = f' {args}' if args else ''
    host.cmd(f'cd {REPO_ROOT} && python3 -m {module_name}{arg_suffix} > {log_file} 2>&1 &')
    print(f'  -  {name:5s} -> {module_name.rsplit(".", 1)[-1]}  (log: {log_file})')


def launch_traffic(net, zones: int):
    print("\n[launcher] Starting farm device processes...")
    _launch(net, 'mon', 'sdn.traffic.monitor', '', 'mon')
    _launch(net, 'gw', 'sdn.traffic.gateway', str(zones), 'gw')
    time.sleep(LAUNCHER_GATEWAY_WAIT)
    _launch(net, 'ws', 'sdn.traffic.weather_station', '', 'ws')
    for z in range(1, zones + 1):
        _launch(net, f'sn{z}', 'sdn.traffic.sensor_node', str(z), f'sn{z}')
    for z in range(1, zones + 1):
        _launch(net, f'vl{z}', 'sdn.traffic.valve_node', str(z), f'vl{z}')
    _launch(
        net,
        'mon',
        'sdn.traffic.background_generator',
        f'monitor_sync {BACKGROUND_INTERVAL} {BACKGROUND_BULK_KB}',
        'bg-mon',
    )
    _launch(
        net,
        'ws',
        'sdn.traffic.background_generator',
        f'weather_archive {BACKGROUND_INTERVAL + 1} {BACKGROUND_BULK_KB}',
        'bg-ws',
    )
    print(f'[launcher] All {2 * zones + 5} device/background processes started.')
    print('[launcher] Follow logs with: tail -f /tmp/agri-gw.log')
