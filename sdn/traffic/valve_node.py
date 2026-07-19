#!/usr/bin/env python3
"""
Valve Controller.

Receives semantic irrigation commands from the Farm Gateway and
simulates valve actuation.

Responsibilities
----------------
- Receive socket messages from the Gateway
- Verify the command targets this valve
- Apply OPEN/CLOSE/SET_FLOW commands
- Maintain the simulated valve state
- Send an acknowledgement back to the Gateway

The valve controller has NO knowledge of:

- RL policies
- ActionConsumer
- ActionStateStore
- FarmAction
- Integration layer

It only executes the command it receives.
"""

import logging
import socket
import sys
import threading

from sdn.traffic.common import recv_msg, send_msg
from sdn.traffic.traffic_config import VALVE_PORT

logging.basicConfig(
    level=logging.INFO,
    format="[VL%(zone)s %(asctime)s] %(message)s",
    datefmt="%H:%M:%S",
)

# ------------------------------------------------------------------
# Simulated valve state
# ------------------------------------------------------------------

valve_open = False
current_flow_rate = 0.0


# ------------------------------------------------------------------
# Command execution
# ------------------------------------------------------------------

def apply_command(
    cmd: str,
    zone: int,
    flow_rate: float | None = None,
):
    """
    Apply a semantic irrigation command to the simulated valve.
    """
    global valve_open
    global current_flow_rate

    if cmd == "OPEN":
        valve_open = True
        log.info("Valve OPENED")

    elif cmd == "CLOSE":
        valve_open = False
        log.info("Valve CLOSED")

    elif cmd == "SET_FLOW":
        if flow_rate is not None:
            current_flow_rate = flow_rate

        log.info(
            "Flow rate set to %.2f (valve=%s)",
            current_flow_rate,
            "OPEN" if valve_open else "CLOSED",
        )

    else:
        log.warning("Unknown command: %s", cmd)


# ------------------------------------------------------------------
# Client handler
# ------------------------------------------------------------------

def handle_client(conn, addr, zone: int):
    try:
        msg = recv_msg(conn)

        if not msg:
            log.warning(
                "Connection from %s closed before payload",
                addr,
            )
            return

        log.info("Received payload: %s", msg)

        target_zone = msg.get("zone")

        if target_zone != zone:
            log.warning(
                "Ignoring payload for zone %s (this valve=%d): %s",
                target_zone,
                zone,
                msg,
            )

            send_msg(
                conn,
                {
                    "status": "wrong_zone",
                    "expected_zone": zone,
                    "received_zone": target_zone,
                },
            )

            return

        cmd = msg.get("command", "UNKNOWN")

        apply_command(
            cmd,
            zone,
            msg.get("flow_rate"),
        )

        send_msg(
            conn,
            {
                "status": "ack",
                "command": cmd,
                "zone": zone,
            },
        )

    except Exception:
        log.exception("Valve handler error")

    finally:
        conn.close()


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------

if __name__ == "__main__":

    zone = int(sys.argv[1]) if len(sys.argv) > 1 else 1

    log = logging.LoggerAdapter(
        logging.getLogger("valve_node"),
        {"zone": zone},
    )

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    srv.bind(("0.0.0.0", VALVE_PORT))
    srv.listen(8)

    log.info(
        "Valve Controller listening on :%d (valve=CLOSED)",
        VALVE_PORT,
    )

    while True:
        conn, addr = srv.accept()
        log.info(
            "Accepted connection from %s",
            addr,
        )

        threading.Thread(
            target=handle_client,
            args=(conn, addr, zone),
            daemon=True,
        ).start()