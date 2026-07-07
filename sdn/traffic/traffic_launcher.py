# #!/usr/bin/env python3
# """
# Traffic Launcher
# ────────────────
# Starts all farm device processes on their respective Mininet hosts.
# Run this AFTER `sudo python3 topology/agri_topology.py --zones N` has
# brought up the network, from a second terminal inside the same WSL session:

#     sudo python3 traffic/traffic_launcher.py --zones 4

# It uses Mininet's Python API to attach to the running network and launch
# background processes on each host using host.popen(), which starts a
# subprocess inside the host's network namespace.

# All process logs are written to /tmp/agri-<role>.log so you can follow them:
#     tail -f /tmp/agri-sn1.log
#     tail -f /tmp/agri-gw.log
# """
# import sys
# import time
# import argparse
# import signal
# import os
# from pathlib import Path

# # ── where traffic scripts live ────────────────────────────────────────────────
# SCRIPT_DIR = Path(__file__).resolve().parent   # traffic/

# # ── launcher ─────────────────────────────────────────────────────────────────
# def launch(net, name: str, cmd: str, log_tag: str):
#     host = net.getNodeByName(name)
#     log_file = f"/tmp/agri-{log_tag}.log"
#     full_cmd = f"python3 {cmd} > {log_file} 2>&1 &"
#     host.cmd(full_cmd)
#     print(f"  ✓  {name:5s}  →  {cmd.split()[0].split('/')[-1]}  (log: {log_file})")

# def run(zones: int):
#     # Import here so the file can be syntax-checked without Mininet installed
#     from mininet.net import Mininet
#     from mininet.cli import CLI

#     # Attach to already-running network
#     # (Mininet does not support attaching to an existing instance directly,
#     # so traffic_launcher must be called from within the topology script,
#     # OR the topology script must import and call launch_traffic() below.)
#     # See integration note at bottom of this file.
#     print(f"[launcher] Starting traffic for {zones} zones")
#     print("[launcher] NOTE: call launch_traffic(net, zones) from agri_topology.py")
#     print("[launcher]       OR run standalone with Mininet already imported below.")

# def launch_traffic(net, zones: int):
#     """
#     Called directly from agri_topology.py after net.start().
#     Pass the live Mininet net object and number of zones.
#     """
#     scripts = SCRIPT_DIR

#     print("\n[launcher] Starting farm device processes...")

#     # Farm Gateway  (must start first — other nodes connect to it)
#     launch(net, "gw",  f"{scripts}/gateway.py {zones}",       "gw")
#     time.sleep(1.5)   # give gateway time to open its sockets

#     # Weather Station
#     launch(net, "ws",  f"{scripts}/weather_station.py",        "ws")

#     # Monitoring Server
#     launch(net, "mon", f"{scripts}/monitor.py",                "mon")

#     # Sensor Nodes  (one per zone)
#     for z in range(1, zones + 1):
#         launch(net, f"sn{z}", f"{scripts}/sensor_node.py {z}", f"sn{z}")

#     # Valve Controllers  (one per zone)
#     for z in range(1, zones + 1):
#         launch(net, f"vl{z}", f"{scripts}/valve_node.py {z}",  f"vl{z}")

#     print(f"[launcher] All {2*zones + 3} processes started.")
#     print("[launcher] Follow logs with:  tail -f /tmp/agri-gw.log")
#     print("[launcher] Or watch all:      tail -f /tmp/agri-*.log")

# # ── standalone entry point ────────────────────────────────────────────────────
# if __name__ == "__main__":
#     parser = argparse.ArgumentParser(description="Smart Agri Traffic Launcher")
#     parser.add_argument("--zones", type=int, default=4)
#     args = parser.parse_args()
#     run(args.zones)





#!/usr/bin/env python3
"""Traffic launcher helper for agri_topology.py integration."""
from pathlib import Path
import time
from traffic.traffic_config import LAUNCHER_GATEWAY_WAIT, BACKGROUND_INTERVAL, BACKGROUND_BULK_KB

SCRIPT_DIR = Path(__file__).resolve().parent


def _launch(net, name: str, cmd: str, log_tag: str):
    host = net.getNodeByName(name)
    log_file = f'/tmp/agri-{log_tag}.log'
    host.cmd(f'python3 {cmd} > {log_file} 2>&1 &')
    print(f'  ✓  {name:5s} -> {Path(cmd.split()[0]).name}  (log: {log_file})')


def launch_traffic(net, zones: int):
    scripts = SCRIPT_DIR
    print("\n[launcher] Starting farm device processes...")
    _launch(net, 'mon', f'{scripts}/monitor.py', 'mon')
    _launch(net, 'gw', f'{scripts}/gateway.py {zones}', 'gw')
    time.sleep(LAUNCHER_GATEWAY_WAIT)
    _launch(net, 'ws', f'{scripts}/weather_station.py', 'ws')
    for z in range(1, zones + 1):
        _launch(net, f'sn{z}', f'{scripts}/sensor_node.py {z}', f'sn{z}')
    for z in range(1, zones + 1):
        _launch(net, f'vl{z}', f'{scripts}/valve_node.py {z}', f'vl{z}')
    _launch(net, 'mon', f'{scripts}/background_generator.py monitor_sync {BACKGROUND_INTERVAL} {BACKGROUND_BULK_KB}', 'bg-mon')
    _launch(net, 'ws', f'{scripts}/background_generator.py weather_archive {BACKGROUND_INTERVAL + 1} {BACKGROUND_BULK_KB}', 'bg-ws')
    print(f'[launcher] All {2 * zones + 5} device/background processes started.')
    print('[launcher] Follow logs with: tail -f /tmp/agri-gw.log')
