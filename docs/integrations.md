# Integrating agents and clients

The bridge is deliberately plain: anything that can send an HTTP request or run a
command can use it. Below are patterns for different agent environments.

## 1. Shell-capable agents (most coding agents)

Agents such as **Claude Code**, **Cursor**, **Codex**, **aider**, **OpenHands**, **DSH**
and custom tool loops can run shell commands. In that case you only need to tell them
about the CLI:

```bash
python3 bridge/figma_bridge.py status
python3 bridge/figma_bridge.py exec /tmp/figma_script.js
python3 bridge/figma_bridge.py export 12:34 /tmp/figma_check.png --scale 1
```

Paste [`examples/agent-prompt-zh.txt`](../examples/agent-prompt-zh.txt) (Chinese) or
[`examples/agent-prompt-en.txt`](../examples/agent-prompt-en.txt) (English) into the
agent's system prompt, or point it at [`agent-guide.md`](agent-guide.md).

The agent writes a JS file, runs `exec`, reads JSON, and verifies with `export`.

## 2. HTTP-only agents

If the agent can call HTTP but not shell, give it two tools:

**figma_exec**

```json
{
  "name": "figma_exec",
  "description": "Execute Figma Plugin API JavaScript in the user's open Figma file. Code is wrapped in an async function; use `return` for a result. Not Node: only figma.* APIs.",
  "parameters": {
    "type": "object",
    "properties": {
      "code": { "type": "string", "description": "JavaScript source, wrapped in async function" },
      "timeout": { "type": "integer", "description": "ms, default 30000, max 600000" },
      "file": { "type": "string", "description": "optional file name/fileKey substring when multiple files are open" }
    },
    "required": ["code"]
  }
}
```

POST to `http://127.0.0.1:9223/exec` with the JSON arguments; response is
`{"ok":true,"result":…}` or `{"ok":false,"error":"…"}`.

**figma_export**

```json
{
  "name": "figma_export",
  "description": "Export a Figma node as PNG/JPG/PDF/SVG (base64).",
  "parameters": {
    "type": "object",
    "properties": {
      "nodeId": { "type": "string", "description": "Figma node id, e.g. 12:34" },
      "format": { "type": "string", "enum": ["PNG", "JPG", "PDF", "SVG"], "default": "PNG" },
      "scale": { "type": "number", "description": "0.05–4, default 1" }
    },
    "required": ["nodeId"]
  }
}
```

POST to `http://127.0.0.1:9223/export`.

If your client supports an "openapi"/"http tool" import, an OpenAPI description can be
derived directly from [`http-api.md`](http-api.md).

## 3. Custom scripts (Python / Node)

```python
import json, urllib.request

def figma_exec(code, timeout=30000):
    body = json.dumps({"code": code, "timeout": timeout}).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:9223/exec", data=body,
        headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout / 1000 + 30))
```

```js
// Node 18+
const res = await fetch('http://127.0.0.1:9223/exec', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ code: 'return figma.root.name', timeout: 30000 }),
});
const data = await res.json();
if (!data.ok) throw new Error(data.error);
console.log(data.result);
```

## 4. MCP-native clients (Claude Desktop, MCP-only hosts)

This bridge speaks **HTTP/CLI, not MCP**. If your client can only talk to MCP servers
and has no shell/HTTP tool:

- use the upstream MCP server instead:
  `npx -y figma-console-mcp` (it uses the same bundled plugin), or
- wrap this bridge in a minimal MCP server of your choice (two tools: `figma_exec`,
  `figma_export`, each forwarding to the HTTP endpoints). The bridge is stateless, so
  the wrapper is small.

MCP clients that also expose a shell/HTTP tool can keep using this bridge. Do not run
the upstream MCP server and this bridge on the same port simultaneously — the plugin
will connect to both if they use different ports, but that is rarely desired.

## 5. Human-in-the-loop prompts

Good defaults to embed in any integration:

- “Confirm `fileContext` from `/status` before editing.”
- “Ask before deleting layers, replacing a page, or running bulk operations.”
- “Export a PNG of the changed node and describe it after each change.”
- “Keep each `exec` under ~20 seconds; split large jobs.”

## 6. Which route should I choose?

| Need | Use |
|---|---|
| Any agent, minimal setup, plugin API freedom | **this bridge** |
| Full MCP tool set (variables, components, version diff, FigJam/Slides) | upstream `figma-console-mcp` |
| No Node/npm, no MCP client configuration | **this bridge** |
| Remote/cloud or multi-user access | neither (local by design); consider upstream cloud mode |

Both routes use the same Figma plugin; this project is independent and not affiliated
with the upstream project.
