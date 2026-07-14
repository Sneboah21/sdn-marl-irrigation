# #!/usr/bin/env python3
# """
# Valve Controller  (runs on host: vlZ  10.0.0.(110+Z))
# ──────────────────────────────────────────────────────
# Listens for irrigation commands from the Farm Gateway:
#   OPEN       — open the irrigation valve
#   CLOSE      — close the irrigation valve
#   SET_FLOW   — acknowledge and set flow rate (future: carry a value)

# Responds with { "status": "ack", "command": <cmd>, "zone": Z }
# """
# import socket
# import json
# import time
# import sys
# import struct
# import logging

# logging.basicConfig(
#     level=logging.INFO,
#     format="[VL%(zone)s %(asctime)s] %(message)s",
#     datefmt="%H:%M:%S",
# )

# VALVE_PORT = 9200

# # ── framing ───────────────────────────────────────────────────────────────────
# def send_msg(sock, payload: dict):
#     data = json.dumps(payload).encode()
#     sock.sendall(struct.pack(">I", len(data)) + data)

# def recv_msg(sock) -> dict | None:
#     raw = _recv_exact(sock, 4)
#     if not raw:
#         return None
#     length = struct.unpack(">I", raw)[0]
#     body = _recv_exact(sock, length)
#     return json.loads(body) if body else None

# def _recv_exact(sock, n):
#     buf = b""
#     while len(buf) < n:
#         chunk = sock.recv(n - len(buf))
#         if not chunk:
#             return None
#         buf += chunk
#     return buf

# # ── valve state ───────────────────────────────────────────────────────────────
# valve_open = False

# def apply_command(cmd: str, zone: int):
#     global valve_open
#     if cmd == "OPEN":
#         valve_open = True
#         print(f"[VL{zone}] ✅ Valve OPENED")
#     elif cmd == "CLOSE":
#         valve_open = False
#         print(f"[VL{zone}] 🔴 Valve CLOSED")
#     elif cmd == "SET_FLOW":
#         print(f"[VL{zone}] 🔧 Flow rate updated (valve={'OPEN' if valve_open else 'CLOSED'})")
#     else:
#         print(f"[VL{zone}] ⚠️  Unknown command: {cmd}")

# # ── connection handler ────────────────────────────────────────────────────────
# def handle_client(conn, addr, zone: int):
#     try:
#         msg = recv_msg(conn)
#         if msg:
#             cmd = msg.get("command", "UNKNOWN")
#             apply_command(cmd, zone)
#             send_msg(conn, {"status": "ack", "command": cmd, "zone": zone})
#     except Exception as e:
#         print(f"[VL{zone}] handler error: {e}")
#     finally:
#         conn.close()

# # ── entry point ───────────────────────────────────────────────────────────────
# if __name__ == "__main__":
#     import threading

#     zone = int(sys.argv[1]) if len(sys.argv) > 1 else 1
#     log = logging.LoggerAdapter(logging.getLogger("valve_node"), {"zone": zone})

#     srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
#     srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
#     srv.bind(("0.0.0.0", VALVE_PORT))
#     srv.listen(8)
#     log.info("Valve Controller listening on :%d  (valve=CLOSED)", VALVE_PORT)

#     while True:
#         conn, addr = srv.accept()
#         threading.Thread(
#             target=handle_client, args=(conn, addr, zone), daemon=True
#         ).start()




#!/usr/bin/env python3
"""Valve Controller."""
import socket
import sys
import threading
import logging
from sdn.traffic.common import send_msg, recv_msg
from sdn.traffic.traffic_config import VALVE_PORT

logging.basicConfig(level=logging.INFO, format='[VL%(zone)s %(asctime)s] %(message)s', datefmt='%H:%M:%S')
valve_open = False


def apply_command(cmd: str, zone: int):
    global valve_open
    if cmd == 'OPEN':
        valve_open = True
        print(f'[VL{zone}] Valve OPENED')
    elif cmd == 'CLOSE':
        valve_open = False
        print(f'[VL{zone}] Valve CLOSED')
    elif cmd == 'SET_FLOW':
        print(f"[VL{zone}] Flow rate updated (valve={'OPEN' if valve_open else 'CLOSED'})")
    else:
        print(f'[VL{zone}] Unknown command: {cmd}')


def handle_client(conn, addr, zone: int):
    try:
        msg = recv_msg(conn)
        if msg:
            cmd = msg.get('command', 'UNKNOWN')
            apply_command(cmd, zone)
            send_msg(conn, {'status': 'ack', 'command': cmd, 'zone': zone})
    except Exception as e:
        print(f'[VL{zone}] handler error: {e}')
    finally:
        conn.close()


if __name__ == '__main__':
    zone = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    log = logging.LoggerAdapter(logging.getLogger('valve_node'), {'zone': zone})
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', VALVE_PORT))
    srv.listen(8)
    log.info('Valve Controller listening on :%d (valve=CLOSED)', VALVE_PORT)
    while True:
        conn, addr = srv.accept()
        threading.Thread(target=handle_client, args=(conn, addr, zone), daemon=True).start()