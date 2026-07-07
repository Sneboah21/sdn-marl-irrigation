#!/usr/bin/env python3
"""Common socket framing helpers for traffic processes."""
import json
import struct


def send_msg(sock, payload: dict):
    data = json.dumps(payload).encode()
    sock.sendall(struct.pack(">I", len(data)) + data)


def recv_msg(sock):
    raw = _recv_exact(sock, 4)
    if not raw:
        return None
    length = struct.unpack(">I", raw)[0]
    body = _recv_exact(sock, length)
    return json.loads(body) if body else None


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf
