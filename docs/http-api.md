# HTTP API reference

The bridge exposes a small JSON API on `http://127.0.0.1:<port>` (default `9223`,
falling back through `9232`).

- No authentication, no TLS — the bridge is intended for local, single-user use.
- Requests and responses are JSON except exported image data, which is base64.
- CORS headers and `OPTIONS` are supported for browser-based agents.
- Request bodies are limited to **64 MB**.

## Port discovery

Start with 9223. If it is occupied, the bridge binds the next free port in
`9223–9232`. The bundled CLI discovers the port automatically. If you need to find it
manually, probe `/health` on each port:

```bash
for p in $(seq 9223 9232); do
  curl -s --max-time 0.4 "http://127.0.0.1:$p/health" && echo " <- port $p"
done
```

A valid bridge answers with `"bridge":"figma-agent-bridge"` in `/health`.

## `GET /`

Tiny discovery document:

```json
{
  "ok": true,
  "bridge": "figma-agent-bridge",
  "version": "1.0.0",
  "endpoints": ["GET /health", "GET /status", "POST /exec", "POST /export"],
  "hint": "POST /exec with {\"code\": \"return figma.root.name\"}"
}
```

## `GET /health`

Liveness + discovery. This exact shape (required fields) is also what the Figma
plugin probes during auto-discovery.

```json
{
  "status": "ok",
  "bridge": "figma-agent-bridge",
  "version": "1.0.0",
  "capabilities": ["status", "exec", "export"],
  "clients": 1,
  "pluginConnected": true,
  "port": 9223,
  "uptime": 42.7,
  "plugins": [
    {
      "connectedAt": 1796220177.55,
      "file": { "fileName": "My Deck", "fileKey": "abc123", "currentPage": "Page 1" },
      "addr": "127.0.0.1:52314"
    }
  ]
}
```

- `clients` — number of connected Figma plugin sessions (files).
- `pluginConnected` — convenience boolean.
- `plugins[].file` — whatever the plugin reported on connect.

## `GET /status`

Same payload as `/health`. Use it as the first call in any agent workflow.

## `POST /exec`

Execute Figma Plugin API code in the connected plugin.

### Request

```json
{
  "code": "return figma.root.name",
  "timeout": 30000,
  "file": "optional file name or fileKey substring"
}
```

| Field | Type | Default | Meaning |
|---|---|---|---|
| `code` | string, required | — | JavaScript source. Wrapped in an async function; top-level `await` allowed; `return` to produce a result. |
| `timeout` | integer ms, optional | `30000` | Plugin-side execution timeout, clamped to `1000–600000`. |
| `file` | string, optional | most recent connection | Target a specific open file by `fileName` / `fileKey` substring. |

### Response

```json
{
  "ok": true,
  "result": { "file": "My Deck", "page": "Page 1" },
  "fileContext": { "fileName": "My Deck", "fileKey": "abc123" },
  "warning": "Code returned an empty array. …"
}
```

- `result` — the JSON value returned by the code. It must be JSON-serializable.
- `fileContext` — the file the code actually ran in; compare it with `/status`.
- `warning` — optional; the plugin’s heuristic for `null`/empty results.
- On failure: `{"ok": false, "error": "..."}`
  (plugin errors are returned with HTTP 200 so agents can read the message).

### Examples

```bash
curl -s -X POST http://127.0.0.1:9223/exec \
  -H 'Content-Type: application/json' \
  -d '{"code": "return figma.currentPage.name"}'
```

```python
import json, urllib.request

body = json.dumps({"code": "return figma.root.name", "timeout": 30000}).encode()
req = urllib.request.Request(
    "http://127.0.0.1:9223/exec", data=body,
    headers={"Content-Type": "application/json"})
print(json.load(urllib.request.urlopen(req))["result"])
```

### Writing code safely

- Return small JSON values (ids, names, counts). Large payloads slow down the plugin
  and the agent context.
- Load a font with `await figma.loadFontAsync({family, style})` before creating or
  editing text; loading many font styles is the usual cause of slowness/timeouts.
- Use `figma.getNodeByIdAsync(id)` for async-safe node lookup (document access is
  `dynamic-page`).
- Some APIs only have async variants in dynamic-page mode (e.g.
  `setReactionsAsync`). Use the async form when the API complains.
- Do not call `figma.closePlugin()` — it would disconnect the bridge.

## `POST /export`

Render a node to an image and return it as base64.

### Request

```json
{ "nodeId": "12:34", "format": "PNG", "scale": 1, "timeout": 120000 }
```

| Field | Type | Default | Meaning |
|---|---|---|---|
| `nodeId` | string, required | — | Figma node id, e.g. `12:34` (frame, group, component, section…). |
| `format` | `PNG` \| `JPG` \| `PDF` \| `SVG` | `PNG` | Raster formats support `scale`; SVG ignores it. |
| `scale` | number | `1` | Clamped to `0.05–4`. |
| `timeout` | integer ms | `120000` | Export timeout. |

### Response

```json
{
  "ok": true,
  "format": "PNG",
  "mime": "image/png",
  "base64": "iVBORw0KGgoAAAANSUhEUg…",
  "fileContext": { "fileName": "My Deck", "fileKey": "abc123" }
}
```

Decode with any base64 decoder:

```bash
curl -s -X POST http://127.0.0.1:9223/export \
  -H 'Content-Type: application/json' \
  -d '{"nodeId":"12:34","format":"PNG","scale":2}' |
  python3 -c 'import sys,json,base64; d=json.load(sys.stdin); open("out.png","wb").write(base64.b64decode(d["base64"]))'
```

Or use the CLI (it finds the port and writes the file):

```bash
python3 bridge/figma_bridge.py export 12:34 out.png --scale 2
```

### Finding node ids

```bash
curl -s -X POST http://127.0.0.1:9223/exec -H 'Content-Type: application/json' \
  -d '{"code":"return figma.currentPage.children.map(n=>({id:n.id,name:n.name,type:n.type}))"}'
```

## `OPTIONS *`

Returns `204` with CORS headers (`Access-Control-Allow-Origin: *`,
`Allow-Methods: GET, POST, OPTIONS`, `Allow-Headers: Content-Type`). Useful for
browser-based agent front-ends.

## Status codes

| Code | When |
|---|---|
| `200` | Normal response. Business errors use `{"ok":false}` with 200. |
| `204` | `OPTIONS` preflight. |
| `400` | Invalid JSON body or missing/invalid `code` / `nodeId` / `format`. |
| `404` | Unknown path. |
| `413` | Request body larger than 64 MB. |
| `500` | Unexpected internal error (unlikely; message included). |

`/exec` and `/export` return `{"ok":false,...}` for *plugin-side* failures
(no plugin connected, execution timeout, Figma exception) so clients can branch on
`ok` instead of HTTP status.

## Timeouts and limits

| Limit | Value |
|---|---|
| Request body | 64 MB |
| `/exec` timeout | 1–600 s (default 30 s) |
| `/export` timeout | default 120 s |
| Export scale | 0.05–4 |
| Connection count | unlimited (one per open file with plugin) |

The bridge waits `timeout + 20 s` for the plugin before giving up with a
`timed out waiting for Figma` error.

## Multi-file targeting

`/status` lists every connected file. Requests can target one:

```json
{"code": "return figma.currentPage.name", "file": "My Deck"}
```

`file` is matched case-insensitively against the `fileName` and `fileKey` reported
by the plugin. Without it, the most recently connected session receives the request.

## Minimal workflow

```bash
# 1) is the bridge + plugin ready, and which file?
curl -s http://127.0.0.1:9223/status

# 2) read-only probe
curl -s -X POST http://127.0.0.1:9223/exec -H 'Content-Type: application/json' \
  -d '{"code":"return {file:figma.root.name, page:figma.currentPage.name}"}'

# 3) make one small change
curl -s -X POST http://127.0.0.1:9223/exec -H 'Content-Type: application/json' \
  -d '{"code":"await figma.loadFontAsync({family:\"Inter\",style:\"Regular\"}); const t=figma.createText(); t.fontName={family:\"Inter\",style:\"Regular\"}; t.characters=\"Edited by agent\"; return {id:t.id}"}'

# 4) export the result and look at it
curl -s -X POST http://127.0.0.1:9223/export -H 'Content-Type: application/json' \
  -d '{"nodeId":"<id from step 3>","format":"PNG","scale":1}' > export.json
```

For an agent-oriented narrative of the same workflow, see
[`agent-guide.md`](agent-guide.md).
