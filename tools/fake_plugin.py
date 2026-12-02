#!/usr/bin/env python3
"""Fake Figma plugin — lets you test the bridge without opening Figma.

It connects to the local bridge, reports a fake file, and answers
EXECUTE_CODE requests. Useful to verify the install end-to-end:

    python3 tools/fake_plugin.py            # in another terminal
    python3 bridge/figma_bridge.py status
    python3 bridge/figma_bridge.py exec examples/probe.js

This file is a development helper only; real use needs Figma Desktop and
the bundled plugin (plugin/manifest.json).
"""
import argparse
import base64
import hashlib
import json
import os
import socket
import struct
import sys
import time

HOST = "127.0.0.1"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def frame(opcode: int, payload: bytes) -> bytes:
    mask = os.urandom(4)
    masked = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    header = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n <= 0xFFFF:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + mask + masked


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("closed")
        buf += chunk
    return buf


def read_msg(sock):
    b1, b2 = recv_exact(sock, 2)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", recv_exact(sock, 8))[0]
    mask = recv_exact(sock, 4) if masked else None
    payload = recv_exact(sock, length) if length else b""
    if mask:
        payload = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    return opcode, payload


def send_json(sock, obj):
    sock.sendall(frame(0x1, json.dumps(obj).encode()))


def fake_result(method, params):
    code = (params or {}).get("code", "")
    if "exportAsync" in code:
        # 1x1 transparent PNG
        b64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
               "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
        return {"success": True, "result": {"b64": b64},
                "resultAnalysis": {"warning": None},
                "fileContext": {"fileName": "fake-file", "fileKey": "fake-key"}}
    return {"success": True,
            "result": {"fake": True, "method": method, "codeLength": len(code),
                       "echo": code[:120]},
            "resultAnalysis": {"warning": None},
            "fileContext": {"fileName": "fake-file", "fileKey": "fake-key"}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9223)
    args = ap.parse_args()

    sock = socket.create_connection((HOST, args.port), timeout=5)
    key = base64.b64encode(os.urandom(16)).decode()
    req = ("GET / HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
           "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n" % (HOST, args.port, key))
    sock.sendall(req.encode())
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(4096)
    if b"101" not in head.split(b"\r\n")[0]:
        print("handshake failed:", head[:200], file=sys.stderr)
        return 1
    print("[fake] connected to bridge on %d" % args.port)
    send_json(sock, {"type": "FILE_INFO", "data": {"fileName": "fake-file", "fileKey": "fake-key",
                                                  "currentPage": "Fake page"}})
    sock.settimeout(None)
    while True:
        opcode, payload = read_msg(sock)
        if opcode == 0x8:
            print("[fake] closed")
            return 0
        if opcode == 0x9:
            sock.sendall(frame(0xA, payload))
            continue
        if opcode not in (0x1, 0x2):
            continue
        try:
            msg = json.loads(payload.decode())
        except Exception:
            continue
        if msg.get("method") == "EXECUTE_CODE":
            send_json(sock, {"id": msg["id"], "result": fake_result(msg["method"], msg.get("params"))})
            print("[fake] handled EXECUTE_CODE id=%s" % msg.get("id"))
        elif "id" in msg:
            send_json(sock, {"id": msg["id"], "result": {"success": True}})


if __name__ == "__main__":
    sys.exit(main())
