# Architecture

How the plugin, the bridge and an agent fit together — and why the bridge looks the
way it does.

## 1. The three processes

```
┌───────────────────────── Figma Desktop ─────────────────────────┐
│                                                                 │
│  Desktop Bridge plugin                                          │
│  ┌────────────────────┐   postMessage    ┌────────────────────┐ │
│  │  plugin sandbox    │ ◀──────────────▶ │  UI iframe         │ │
│  │  code.js           │                  │  ui.html           │ │
│  │  has figma.* API   │                  │  has network       │ │
│  └────────────────────┘                  └─────────┬──────────┘ │
└────────────────────────────────────────────────────┼────────────┘
                                                     │ WebSocket (localhost)
                                                     ▼
                              ┌──────────────────────────────────┐
                              │  figma_bridge.py (this project)   │
                              │  HTTP :9223  +  WS :9223          │
                              └───────────────┬──────────────────┘
                                              │ HTTP/JSON
                                              ▼
                              ┌──────────────────────────────────┐
                              │  agent (any language / tool)      │
                              │  curl, Python, Node, CLI…         │
                              └──────────────────────────────────┘
```

Two Figma facts drive the design:

1. **Only the plugin can touch the document.** External processes cannot call
   `figma.*` directly; the plugin sandbox is the only place with document access.
2. **Only the UI iframe has network access.** The plugin sandbox cannot open sockets,
   so the UI iframe holds the WebSocket and relays commands via `postMessage`.

The plugin therefore needs a WebSocket peer that speaks its command protocol.
Upstream that peer is the `figma-console-mcp` MCP server. This project replaces it
with a small Python process that exposes the same plugin-facing protocol plus a
much simpler agent-facing API.

## 2. Connection lifecycle

```
plugin                                 bridge
  │                                      │
  │  GET /health (ports 9223…9232)       │
  │ ────────────────────────────────────▶│  200 {"status":"ok","version":"1.0.0","clients":0,…}
  │                                      │
  │  WebSocket handshake (ws://localhost:PORT)
  │ ────────────────────────────────────▶│
  │ ◀────────────────────────────────────│  {"type":"SERVER_HELLO","data":{port,pid,serverVersion}}
  │                                      │
  │  {"type":"FILE_INFO","data":{fileName,fileKey,currentPage}}   (plugin → bridge)
  │ ────────────────────────────────────▶│
  │                                      │
  │  {"id":"r…","method":"EXECUTE_CODE", "params":{"code","timeout"}}
  │ ◀────────────────────────────────────│
  │  {"id":"r…","result":{"success":true,"result":…,"fileContext":{…}}}
  │ ────────────────────────────────────▶│
```

### Plugin-side discovery

The plugin UI (`ui.html`, upstream v1.40.9) scans `9223–9232`:

- while disconnected: every 3 s; while connected: every 10 s;
- `fetch('http://localhost:' + port + '/health')` with a 1.5 s timeout;
- a port is accepted only if the JSON matches
  `{status: "ok", version: <string>, clients: <defined>}`.

That payload shape is the compatibility contract between this bridge and the plugin.
`/health` is also useful to agents as a cheap liveness check.

### File identification

After connecting, the plugin calls its own `GET_FILE_INFO` and sends
`{"type":"FILE_INFO","data":{fileName,fileKey,currentPage}}`. The bridge keeps this
per connection and exposes it in `/status`, which is how agents (and humans) verify
they are about to edit the right file.

### Multiple files / multiple bridges

Each Figma file with the plugin open creates its own WebSocket connection. The
plugin also connects to *all* bridges it finds in the port range, which supports
several agent clients at once.

The bridge keeps all plugin connections and routes `/exec` to the most recent one
unless the request includes `"file": "<fileName or fileKey substring>"`.

## 3. Request protocol

Bridge → plugin messages are JSON-RPC-shaped:

```json
{"id": "r1a2b3c4d", "method": "EXECUTE_CODE", "params": {"code": "...", "timeout": 30000}}
```

The plugin exposes many methods (`EXECUTE_CODE`, `UPDATE_VARIABLE`,
`GET_LOCAL_COMPONENTS`, …). **This bridge only uses `EXECUTE_CODE`** because Plugin
API code can do everything the other methods can; keeping the surface tiny is what
makes the bridge dependency-free and easy to maintain.

Plugin → bridge responses:

```json
{"id": "r1a2b3c4d", "result": {
  "success": true,
  "result": <value returned by user code>,
  "resultAnalysis": {"type": "object", "isEmpty": false, "warning": null},
  "fileContext": {"fileName": "…", "fileKey": "…"}
}}
```

or, on failure:

```json
{"id": "r1a2b3c4d", "result": {"success": false, "error": "TypeError: …"}}
```

The bridge unwraps this into the agent-facing shape:

```json
{"ok": true, "result": <value>, "fileContext": {…}, "warning": "…"}
```

### Code execution semantics

Inside `code.js` upstream:

```js
var wrappedCode = "(async function() {\n" + msg.code + "\n})()";
var codePromise = eval(wrappedCode);
var result = await Promise.race([codePromise, timeoutPromise]);
```

So agent code:

- runs in the plugin sandbox, not Node;
- may use top-level `await`;
- must `return` to produce a value;
- is raced against the plugin-side timeout (`timeout` parameter, default 5 s in
  upstream, 30 s default in this bridge);
- can read/write `figma.*`, create nodes, load fonts, export, etc.

## 4. Bridge internals

`bridge/figma_bridge.py` is one file, standard library only:

- **Dual-protocol socket handler.** A connection starts as a plain HTTP request.
  If it carries `Upgrade: websocket`, the bridge completes the RFC 6455 handshake
  and enters the frame loop; otherwise it is handled as a JSON HTTP request.
- **Listeners.** IPv4 `127.0.0.1` is required; IPv6 `::1` is attempted on the same
  port so `ws://localhost` works regardless of resolver order. Preferred port is
  9223, falling back through 9232.
- **Threads.** One accept loop per listener, one thread per connection. Plugin
  connections hold a `pending` map of request ids → events. HTTP requests are
  short-lived.
- **Frame codec.** Hand-rolled RFC 6455 text/ping/pong/close frames (client frames
  are masked; server frames are not). No `websockets`/`ws` dependency.
- **HTTP routes.** `/health`, `/status`, `/exec`, `/export`, `GET /`; CORS headers
  and `OPTIONS` for browser-based agents. Bodies capped at 64 MB.
- **Timeouts.** `/exec` timeout clamped to 1 s–600 s; the bridge waits
  `timeout + 20 s` for the plugin response. `/export` defaults to 120 s.
- **Disconnect cleanup.** Abrupt socket loss marks the connection dead, fails all
  pending requests, removes it from `/status`, and makes later `/exec` calls return a
  clear “No Figma plugin connected” error.

No state is written to disk; the bridge is stateless apart from live connections.

## 5. Security model

- Listens on loopback only (`127.0.0.1`, `::1`). There is no authentication and no
  TLS: the trust boundary is “programs running as the same OS user”.
- `/exec` is equivalent to `figma_execute`: it can read and modify the open
  document, including deletion. Treat any agent with access as having the same
  permissions as the Figma user.
- `/export` can exfiltrate rendering of the document; don’t expose the port via
  tunnels, reverse proxies or public bindings.
- The plugin’s manifest is `networkAccess`-restricted to `localhost:9223–9232`
  (+ the upstream cloud relay, which this project does not use).

## 6. Compatibility and upgrading

- Bundled plugin: upstream `figma-console-mcp` **v1.40.9**, unmodified.
- Bridge protocol surface: WebSocket + `EXECUTE_CODE` + `/health` contract.
- If upstream changes the plugin’s message protocol, the minimal bridge must be
  updated; see [`development.md`](development.md) for the upgrade recipe.
- The plugin also supports the upstream cloud relay and many other MCP methods;
  none of those are used here.

## 7. Non-goals

- Full MCP parity (variables, components, version diff, FigJam/Slides helpers).
- Remote/multi-user operation, authentication, or cloud relay.
- Event streaming to agents (selection/document change events are ignored).
- Screenshotting the editor viewport (Figma does not expose it to plugins); use
  `/export` on a node instead.

If you need any of the above, use the upstream
[`figma-console-mcp`](https://github.com/southleft/figma-console-mcp) server — the
bundled plugin is the same one.
