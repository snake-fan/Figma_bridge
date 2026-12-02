#!/usr/bin/env python3
"""Figma Agent Bridge — a dependency-free local bridge between the Figma
Desktop Bridge plugin and ANY agent (Claude Code, Cursor, Codex, DSH, ...).

Project: https://github.com/snake-fan/Figma_bridge  ·  License: MIT

It replaces the npm MCP server with a tiny HTTP+WebSocket server (Python
standard library only). The plugin connects over WebSocket; agents call a
simple JSON HTTP API (or the built-in CLI) to execute Figma Plugin API code.

    python3 figma_bridge.py serve            # start bridge (ports 9223-9232)
    python3 figma_bridge.py status           # bridge + plugin status
    python3 figma_bridge.py exec probe.js    # run code in the open Figma file
    python3 figma_bridge.py export 12:34 out.png --scale 2
    python3 figma_bridge.py wait --timeout 60

HTTP API (localhost only):
    GET  /health                     -> {"status":"ok","version":...,"clients":N,...}
    GET  /status                     -> same, with connected file info
    POST /exec    {"code": "...", "timeout": 30000, "file": "optional-name"}
    POST /export  {"nodeId":"1:2","format":"PNG","scale":1}

Code runs inside the Figma plugin sandbox, is wrapped in an async function,
so top-level `await` works and you must `return` the value you want back.

The bundled Figma plugin is from figma-console-mcp (MIT, Southleft) — see
UPSTREAM-LICENSE-figma-console-mcp.txt. This bridge is an independent,
minimal replacement for the MCP server part and is not affiliated with it.
"""
import argparse
import base64
import hashlib
import json
import os
import signal
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request

VERSION = "1.0.0"
HOST = "127.0.0.1"
PORT_RANGE = list(range(9223, 9233))
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
REASONS = {101: "Switching Protocols", 200: "OK", 204: "No Content", 400: "Bad Request",
           404: "Not Found", 405: "Method Not Allowed", 413: "Payload Too Large",
           500: "Internal Server Error", 503: "Service Unavailable"}
MAX_BODY = 64 * 1024 * 1024  # 64 MB of JSON/code per request
VERBOSE = False


def log(msg: str) -> None:
    print(msg, flush=True)


def vlog(msg: str) -> None:
    if VERBOSE:
        log(msg)


class BridgeError(Exception):
    pass


# --------------------------------------------------------------------------- #
# WebSocket helpers
# --------------------------------------------------------------------------- #
def _ws_frame(opcode: int, payload: bytes) -> bytes:
    header = bytearray([0x80 | opcode])
    n = len(payload)
    if n < 126:
        header.append(n)
    elif n <= 0xFFFF:
        header.append(126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(127)
        header.extend(struct.pack("!Q", n))
    return bytes(header) + payload


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("socket closed")
        buf += chunk
    return buf


def _read_ws_message(sock: socket.socket):
    b1, b2 = _recv_exact(sock, 2)
    fin = bool(b1 & 0x80)
    opcode = b1 & 0x0F
    masked = bool(b2 & 0x80)
    length = b2 & 0x7F
    if length == 126:
        length = struct.unpack("!H", _recv_exact(sock, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
    mask = _recv_exact(sock, 4) if masked else None
    payload = _recv_exact(sock, length) if length else b""
    if mask:
        payload = bytes(payload[i] ^ mask[i % 4] for i in range(len(payload)))
    return fin, opcode, payload


def _ws_handshake(sock: socket.socket, headers: dict) -> None:
    key = headers.get("sec-websocket-key")
    if not key:
        raise ConnectionError("missing Sec-WebSocket-Key")
    accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
    resp = ("HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            "Sec-WebSocket-Accept: %s\r\n\r\n" % accept)
    sock.sendall(resp.encode())


# --------------------------------------------------------------------------- #
# Plugin connection
# --------------------------------------------------------------------------- #
class PluginConnection:
    def __init__(self, sock: socket.socket, addr, core: "BridgeCore"):
        self.sock = sock
        self.addr = addr
        self.core = core
        self.send_lock = threading.Lock()
        self.pending = {}
        self.pending_lock = threading.Lock()
        self.file_info = {}
        self.connected_at = time.time()
        self.alive = True

    # -- low level ----------------------------------------------------------
    def send_text(self, text: str) -> None:
        frame = _ws_frame(0x1, text.encode("utf-8"))
        with self.send_lock:
            if not self.alive:
                raise BridgeError("connection closed")
            self.sock.sendall(frame)

    def send_json(self, obj) -> None:
        self.send_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))

    def close(self) -> None:
        self.alive = False
        try:
            self.sock.sendall(_ws_frame(0x8, b""))
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass
        with self.pending_lock:
            slots = list(self.pending.values())
            self.pending.clear()
        for slot in slots:
            slot["error"] = "plugin connection closed"
            slot["event"].set()

    # -- request/response ---------------------------------------------------
    def call(self, method: str, params: dict, timeout_ms: int):
        req_id = "r" + base64.b16encode(os.urandom(6)).decode()
        slot = {"event": threading.Event(), "result": None, "error": None}
        with self.pending_lock:
            self.pending[req_id] = slot
        try:
            self.send_json({"id": req_id, "method": method, "params": params})
        except Exception as exc:
            with self.pending_lock:
                self.pending.pop(req_id, None)
            raise BridgeError("failed to send to plugin: %s" % exc)
        if not slot["event"].wait(timeout_ms / 1000.0 + 20):
            with self.pending_lock:
                self.pending.pop(req_id, None)
            raise BridgeError("timed out waiting for Figma after %d ms" % timeout_ms)
        with self.pending_lock:
            self.pending.pop(req_id, None)
        if slot["error"]:
            raise BridgeError(str(slot["error"]))
        return slot["result"]

    def resolve(self, msg: dict) -> None:
        rid = msg.get("id")
        if rid is None:
            return
        with self.pending_lock:
            slot = self.pending.get(rid)
        if not slot:
            return
        if "error" in msg:
            slot["error"] = msg["error"]
        else:
            slot["result"] = msg.get("result")
        slot["event"].set()

    # -- inbound ------------------------------------------------------------
    def handle_message(self, msg: dict) -> None:
        if msg.get("id") is not None and ("result" in msg or "error" in msg):
            self.resolve(msg)
            return
        mtype = msg.get("type")
        if mtype == "FILE_INFO" and isinstance(msg.get("data"), dict):
            self.file_info = msg["data"]
            name = self.file_info.get("fileName", "?")
            page = self.file_info.get("currentPage", "?")
            log('[bridge] file: "%s" (page: "%s")' % (name, page))
        # VARIABLES_DATA / DOCUMENT_CHANGE / SELECTION_CHANGE etc. are ignored:
        # the bridge executes code on demand and keeps no document cache.

    def to_status(self) -> dict:
        return {
            "connectedAt": self.connected_at,
            "file": self.file_info,
            "addr": "%s:%s" % self.addr[:2],
        }


# --------------------------------------------------------------------------- #
# Core registry
# --------------------------------------------------------------------------- #
class BridgeCore:
    def __init__(self, port: int):
        self.port = port
        self.plugins = []
        self.lock = threading.Lock()
        self.started_at = time.time()

    def add(self, conn: PluginConnection) -> None:
        with self.lock:
            self.plugins.append(conn)
        log("[bridge] Figma plugin connected from %s:%s" % conn.addr[:2])

    def remove(self, conn: PluginConnection) -> None:
        with self.lock:
            if conn in self.plugins:
                self.plugins.remove(conn)
        log("[bridge] Figma plugin disconnected")

    def pick(self, file_hint=None) -> PluginConnection:
        with self.lock:
            candidates = [p for p in self.plugins if p.alive]
        if file_hint:
            needle = str(file_hint).lower()
            filtered = []
            for p in candidates:
                blob = json.dumps(p.file_info, ensure_ascii=False).lower()
                if needle in blob:
                    filtered.append(p)
            candidates = filtered
        if not candidates:
            raise BridgeError(
                "No Figma plugin connected. Open Figma Desktop and run "
                "Plugins > Development > Figma Desktop Bridge.")
        return candidates[-1]

    def status(self) -> dict:
        with self.lock:
            plugins = list(self.plugins)
        return {
            "status": "ok",
            "bridge": "figma-agent-bridge",
            "version": VERSION,
            "capabilities": ["status", "exec", "export"],
            "clients": len(plugins),
            "pluginConnected": bool(plugins),
            "port": self.port,
            "uptime": round(time.time() - self.started_at, 1),
            "plugins": [p.to_status() for p in plugins],
        }

    def exec_code(self, code: str, timeout_ms: int = 30000, file_hint=None) -> dict:
        conn = self.pick(file_hint)
        name = (conn.file_info or {}).get("fileName", "?")
        started = time.time()
        try:
            raw = conn.call("EXECUTE_CODE", {"code": code, "timeout": timeout_ms}, timeout_ms)
            out = unwrap_execute(raw)
            vlog("[exec] %.0f ms ok -> %s" % ((time.time() - started) * 1000, name))
            return out
        except BridgeError:
            vlog("[exec] %.0f ms FAILED -> %s" % ((time.time() - started) * 1000, name))
            raise


def unwrap_execute(raw) -> dict:
    if not isinstance(raw, dict):
        return {"result": raw}
    if raw.get("success") is False:
        raise BridgeError(raw.get("error") or "plugin reported an error")
    out = {"result": raw.get("result")}
    if raw.get("fileContext"):
        out["fileContext"] = raw["fileContext"]
    warning = (raw.get("resultAnalysis") or {}).get("warning")
    if warning:
        out["warning"] = warning
    return out


# --------------------------------------------------------------------------- #
# HTTP handling
# --------------------------------------------------------------------------- #
CORS = ("Access-Control-Allow-Origin: *\r\n"
        "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
        "Access-Control-Allow-Headers: Content-Type\r\n"
        "Access-Control-Allow-Private-Network: true\r\n")


def _send_http(sock: socket.socket, status: int, obj) -> None:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    head = ("HTTP/1.1 %d %s\r\n"
            "Content-Type: application/json; charset=utf-8\r\n"
            "Content-Length: %d\r\n"
            "Connection: close\r\n%s\r\n" %
            (status, REASONS.get(status, "OK"), len(body), CORS))
    sock.sendall(head.encode("utf-8") + body)


def _route(core: BridgeCore, method: str, path: str, body: bytes, headers: dict):
    path = path.split("?")[0]
    if method == "OPTIONS":
        return 204, {}
    if method == "GET" and path in ("/health", "/status"):
        return 200, core.status()
    if method == "POST" and path == "/exec":
        try:
            req = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            return 400, {"ok": False, "error": "invalid JSON body"}
        code = req.get("code")
        if not isinstance(code, str) or not code.strip():
            return 400, {"ok": False, "error": "missing 'code' (string)"}
        try:
            timeout_ms = int(req.get("timeout") or 30000)
        except Exception:
            timeout_ms = 30000
        timeout_ms = max(1000, min(timeout_ms, 600000))
        try:
            out = core.exec_code(code, timeout_ms, req.get("file"))
            return 200, dict({"ok": True}, **out)
        except BridgeError as exc:
            return 200, {"ok": False, "error": str(exc)}
        except Exception as exc:
            return 500, {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    if method == "POST" and path == "/export":
        try:
            req = json.loads(body.decode("utf-8") or "{}")
        except Exception:
            return 400, {"ok": False, "error": "invalid JSON body"}
        node_id = req.get("nodeId")
        if not isinstance(node_id, str) or not node_id.strip():
            return 400, {"ok": False, "error": "missing 'nodeId' (string, e.g. '1:23')"}
        fmt = str(req.get("format") or "PNG").upper()
        if fmt not in ("PNG", "JPG", "PDF", "SVG"):
            return 400, {"ok": False, "error": "format must be PNG, JPG, PDF or SVG"}
        try:
            scale = float(req.get("scale") or 1)
        except Exception:
            scale = 1.0
        scale = max(0.05, min(scale, 4.0))
        try:
            timeout_ms = int(req.get("timeout") or 120000)
        except Exception:
            timeout_ms = 120000
        if fmt == "SVG":
            code = (
                "const node = await figma.getNodeByIdAsync(%s);\n"
                "if (!node) throw new Error('Node not found: %s');\n"
                "const bytes = await node.exportAsync({ format: 'SVG' });\n"
                "return { b64: figma.base64Encode(bytes) };\n" % (json.dumps(node_id), node_id)
            )
        else:
            code = (
                "const node = await figma.getNodeByIdAsync(%s);\n"
                "if (!node) throw new Error('Node not found: %s');\n"
                "const bytes = await node.exportAsync({ format: %s, constraint: { type: 'SCALE', value: %s } });\n"
                "return { b64: figma.base64Encode(bytes) };\n" % (json.dumps(node_id), node_id, json.dumps(fmt), scale)
            )
        try:
            out = core.exec_code(code, timeout_ms, req.get("file"))
            b64 = (out.get("result") or {}).get("b64") if isinstance(out.get("result"), dict) else None
            if not b64:
                raise BridgeError("plugin did not return image data")
            mime = {"PNG": "image/png", "JPG": "image/jpeg", "PDF": "application/pdf", "SVG": "image/svg+xml"}[fmt]
            return 200, {"ok": True, "format": fmt, "mime": mime, "base64": b64,
                         "fileContext": out.get("fileContext")}
        except BridgeError as exc:
            return 200, {"ok": False, "error": str(exc)}
        except Exception as exc:
            return 500, {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}
    if method == "GET" and path == "/":
        return 200, {
            "ok": True,
            "bridge": "figma-agent-bridge",
            "version": VERSION,
            "endpoints": ["GET /health", "GET /status", "POST /exec", "POST /export"],
            "hint": "POST /exec with {\"code\": \"return figma.root.name\"}",
        }
    return 404, {"ok": False, "error": "not found: %s %s" % (method, path)}


def _handle_connection(core: BridgeCore, sock: socket.socket, addr) -> None:
    try:
        sock.settimeout(180)
        raw = b""
        while b"\r\n\r\n" not in raw:
            chunk = sock.recv(4096)
            if not chunk:
                return
            raw += chunk
            if len(raw) > 262144:
                return
        head, rest = raw.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 2:
            return
        method, path = parts[0].upper(), parts[1]
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()

        if headers.get("upgrade", "").lower() == "websocket":
            _ws_handshake(sock, headers)
            conn = PluginConnection(sock, addr, core)
            core.add(conn)
            try:
                conn.send_json({"type": "SERVER_HELLO", "data": {
                    "port": core.port, "pid": os.getpid(), "serverVersion": VERSION}})
            except Exception:
                pass
            sock.settimeout(None)
            try:
                _ws_loop(conn)
            finally:
                core.remove(conn)
                conn.close()
            return

        content_length = 0
        try:
            content_length = int(headers.get("content-length") or 0)
        except Exception:
            content_length = 0
        if content_length > MAX_BODY:
            _send_http(sock, 413, {"ok": False, "error": "request body too large (max 64 MB)"})
            return
        body = rest
        while len(body) < content_length:
            chunk = sock.recv(min(1 << 20, content_length - len(body)))
            if not chunk:
                break
            body += chunk
        status, payload = _route(core, method, path, body[:content_length], headers)
        _send_http(sock, status, payload)
    except Exception:
        pass
    finally:
        try:
            sock.close()
        except Exception:
            pass


def _ws_loop(conn: PluginConnection) -> None:
    fragmented = b""
    while conn.alive:
        fin, opcode, payload = _read_ws_message(conn.sock)
        if opcode == 0x8:  # close
            try:
                conn.sock.sendall(_ws_frame(0x8, b""))
            except Exception:
                pass
            break
        if opcode == 0x9:  # ping
            try:
                conn.sock.sendall(_ws_frame(0xA, payload))
            except Exception:
                break
            continue
        if opcode == 0xA:  # pong
            continue
        if opcode in (0x1, 0x2):
            if fin:
                message = payload
            else:
                fragmented = payload
                continue
        elif opcode == 0x0:
            fragmented += payload
            if not fin:
                continue
            message = fragmented
            fragmented = b""
        else:
            continue
        try:
            obj = json.loads(message.decode("utf-8"))
        except Exception:
            continue
        if isinstance(obj, dict):
            conn.handle_message(obj)


# --------------------------------------------------------------------------- #
# Server startup
# --------------------------------------------------------------------------- #
def _accept_forever(server: socket.socket, core: "BridgeCore") -> None:
    while True:
        try:
            sock, addr = server.accept()
        except OSError:
            return
        threading.Thread(target=_handle_connection, args=(core, sock, addr), daemon=True).start()


def serve(port_hint: int, verbose: bool = False) -> None:
    global VERBOSE
    VERBOSE = verbose
    server = None
    chosen = None
    candidates = [port_hint] + [p for p in PORT_RANGE if p != port_hint]
    for port in candidates:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((HOST, port))
            s.listen(128)
            server, chosen = s, port
            break
        except OSError:
            try:
                s.close()
            except Exception:
                pass
            continue
    if server is None:
        raise SystemExit("Could not bind any port in %d-%d" % (PORT_RANGE[0], PORT_RANGE[-1]))

    core = BridgeCore(chosen)
    log("Figma Agent Bridge v%s" % VERSION)
    log("  server : http://%s:%d" % (HOST, chosen))
    log("  plugin : Figma Desktop > Plugins > Development > Figma Desktop Bridge")
    log("  agent  : POST http://%s:%d/exec  {\"code\": \"return figma.root.name\"}" % (HOST, chosen))
    if verbose:
        log("  mode   : verbose")
    log("  stop   : Ctrl+C")
    log("")

    # Also listen on IPv6 loopback so ws://localhost works whether the browser
    # resolves localhost to ::1 or 127.0.0.1 (best effort).
    ipv6_server = None
    try:
        s6 = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
        s6.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s6.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        s6.bind(("::1", chosen))
        s6.listen(128)
        ipv6_server = s6
        threading.Thread(target=_accept_forever, args=(ipv6_server, core), daemon=True).start()
    except Exception:
        ipv6_server = None

    def _shutdown(signum, frame):
        log("\n[bridge] shutting down")
        for srv in (server, ipv6_server):
            try:
                if srv:
                    srv.close()
            except Exception:
                pass
        sys.exit(0)

    try:
        signal.signal(signal.SIGINT, _shutdown)
        signal.signal(signal.SIGTERM, _shutdown)
    except Exception:
        pass

    _accept_forever(server, core)


# --------------------------------------------------------------------------- #
# CLI client
# --------------------------------------------------------------------------- #
def _http_json(url: str, payload=None, timeout: float = 10.0) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _discover(port=None):
    ports = [port] if port else PORT_RANGE
    for candidate in ports:
        try:
            data = _http_json("http://%s:%d/health" % (HOST, candidate), timeout=1.5)
            if isinstance(data, dict) and data.get("status") == "ok" and "version" in data:
                return candidate, data
        except Exception:
            continue
    raise SystemExit("Bridge is not running. Start it with: python3 figma_bridge.py serve")


def cli_status(args) -> int:
    port, data = _discover(args.port)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cli_wait(args) -> int:
    deadline = time.time() + args.timeout
    while time.time() < deadline:
        try:
            port, data = _discover(args.port)
            if data.get("pluginConnected"):
                print(json.dumps(data, ensure_ascii=False, indent=2))
                return 0
        except SystemExit:
            pass
        time.sleep(1)
    print(json.dumps({"ok": False, "error": "plugin did not connect within %ss" % args.timeout}))
    return 1


def cli_exec(args) -> int:
    if args.file == "-":
        code = sys.stdin.read()
    else:
        with open(args.file, "r", encoding="utf-8") as fh:
            code = fh.read()
    port, _ = _discover(args.port)
    result = _http_json("http://%s:%d/exec" % (HOST, port),
                        {"code": code, "timeout": args.timeout}, timeout=args.timeout / 1000.0 + 60)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print(json.dumps({"ok": result.get("ok"), "saved": args.out}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


def cli_export(args) -> int:
    port, _ = _discover(args.port)
    result = _http_json("http://%s:%d/export" % (HOST, port),
                        {"nodeId": args.node_id, "format": args.format, "scale": args.scale,
                         "timeout": args.timeout}, timeout=args.timeout / 1000.0 + 60)
    if not result.get("ok"):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1
    data = base64.b64decode(result["base64"])
    with open(args.out, "wb") as fh:
        fh.write(data)
    print(json.dumps({"ok": True, "file": os.path.abspath(args.out), "bytes": len(data),
                      "mime": result.get("mime")}, ensure_ascii=False))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="figma_bridge.py",
        description="Dependency-free local bridge between the Figma Desktop Bridge plugin and any agent.")
    parser.add_argument("--version", action="version", version="figma-agent-bridge " + VERSION)
    sub = parser.add_subparsers(dest="command")

    p_serve = sub.add_parser("serve", help="start the local bridge server")
    p_serve.add_argument("--port", type=int, default=9223, help="preferred port (default 9223)")
    p_serve.add_argument("-v", "--verbose", action="store_true", help="log every execution and connection")

    p_status = sub.add_parser("status", help="show bridge and plugin status")
    p_status.add_argument("--port", type=int, default=None)

    p_wait = sub.add_parser("wait", help="wait until a Figma plugin connects")
    p_wait.add_argument("--timeout", type=int, default=60)
    p_wait.add_argument("--port", type=int, default=None)

    p_exec = sub.add_parser("exec", help="execute Figma Plugin API code from a file (or - for stdin)")
    p_exec.add_argument("file")
    p_exec.add_argument("--timeout", type=int, default=30000)
    p_exec.add_argument("--port", type=int, default=None)
    p_exec.add_argument("--out", default=None, help="save the full JSON response to this file")

    p_export = sub.add_parser("export", help="export a Figma node to an image file")
    p_export.add_argument("node_id")
    p_export.add_argument("out")
    p_export.add_argument("--format", default="PNG", choices=["PNG", "JPG", "PDF", "SVG"])
    p_export.add_argument("--scale", type=float, default=1.0)
    p_export.add_argument("--timeout", type=int, default=120000)
    p_export.add_argument("--port", type=int, default=None)

    args = parser.parse_args(argv)
    if args.command == "serve":
        serve(args.port, args.verbose)
        return 0
    if args.command == "status":
        return cli_status(args)
    if args.command == "wait":
        return cli_wait(args)
    if args.command == "exec":
        return cli_exec(args)
    if args.command == "export":
        return cli_export(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
