# Figma Agent Bridge

**Give any AI agent read/write access to your open Figma file — without Node, npm, or MCP setup.**

[![tests](https://github.com/snake-fan/Figma_bridge/actions/workflows/tests.yml/badge.svg)](https://github.com/snake-fan/Figma_bridge/actions/workflows/tests.yml)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![python: 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/)

**[中文说明 →](README.zh-CN.md)**

---

## What it is

The **Figma Desktop Bridge** plugin lets external tools execute Figma Plugin API code
against the file you have open. Normally that plugin expects the
[`figma-console-mcp`](https://github.com/southleft/figma-console-mcp) server: a Node
process plus an MCP client configuration.

This project keeps the same plugin but replaces the server with a **single, local,
dependency-free Python bridge**:

```
┌──────────────────┐   HTTP/JSON    ┌────────────────────┐   WebSocket    ┌────────────────────┐
│  your agent      │ ─────────────▶ │  figma_bridge.py   │ ─────────────▶ │  Figma Desktop     │
│  (Claude Code,   │  /status       │  127.0.0.1:9223    │  EXECUTE_CODE  │  + Desktop Bridge  │
│   Cursor, Codex, │  /exec         │  (localhost only)  │  JSON-RPC      │  plugin            │
│   DSH, scripts)  │  /export       │                    │                │                    │
└──────────────────┘                └────────────────────┘                └─────────┬──────────┘
                                                                                    │
                                                                          your open Figma file
```

A terminal helper is included too, so even an agent that only knows how to run shell
commands can use it:

```bash
python3 bridge/figma_bridge.py exec my_script.js
python3 bridge/figma_bridge.py export 12:34 screenshot.png --scale 2
```

## Features

- **Zero dependencies** — Python standard library only (3.9+); no Node, npm, MCP client, or third-party packages.
- **Works with any agent** — anything that can make an HTTP request or run a CLI command.
- **Full Plugin API** — not a limited tool set: your agent writes Figma Plugin API JavaScript, including top-level `await`.
- **Read and write** — inspect pages/selection, create frames and text, edit layers, load fonts, group, style, export.
- **Visual verification** — `/export` returns PNG/JPG/PDF/SVG base64 for any node; agents can check their own work.
- **Multiple open files** — the plugin joins on several connections; target a file with `"file": "name"`.
- **Automatic port discovery** — tries `9223–9232`; the CLI finds the bridge for you.
- **IPv4 + IPv6 loopback** — `localhost` works whichever stack the browser resolves first.
- **Localhost only** — binds `127.0.0.1` / `::1`; nothing is exposed to the network.
- **Battery-included docs** — agent guide, HTTP reference, architecture, troubleshooting, examples.
- **Tested** — protocol test suite with a simulated plugin; CI on Linux, macOS and Windows.

## Requirements

| Component | Requirement |
|---|---|
| Figma | **Figma Desktop app** (development plugins are not available in the browser) |
| Python | Python **3.9+** (macOS: `xcode-select --install`; Windows: [python.org](https://www.python.org/downloads/) with *Add to PATH*) |
| OS | macOS, Windows, Linux |

No pip install, no npm install.

## Quick start

### 1. Get the project

```bash
git clone https://github.com/snake-fan/Figma_bridge.git
cd Figma_bridge
```

### 2. Install the Figma plugin (one time)

1. Open the **Figma Desktop app** and any design file.
2. Menu **Plugins → Development → Import plugin from manifest…**
   (Chinese UI: **插件 → 开发 → 从 manifest 导入插件…**)
3. Select `plugin/manifest.json` from this repository.
4. The plugin **Figma Desktop Bridge** now appears under **Plugins → Development**.

### 3. Start the bridge (once per session)

```bash
# macOS / Linux
python3 bridge/figma_bridge.py serve

# Windows
py -3 bridge\figma_bridge.py serve
```

or double-click `bridge/run.command` (macOS) / `bridge/run.bat` (Windows).

You should see:

```
Figma Agent Bridge v1.0.0
  server : http://127.0.0.1:9223
  plugin : Figma Desktop > Plugins > Development > Figma Desktop Bridge
  agent  : POST http://127.0.0.1:9223/exec  {"code": "return figma.root.name"}
  stop   : Ctrl+C
```

### 4. Open the plugin in Figma

**Plugins → Development → Figma Desktop Bridge**. It scans `localhost:9223–9232`
and connects automatically (green/active in the plugin window).

### 5. Verify

```bash
python3 bridge/figma_bridge.py status
# → "pluginConnected": true, and the current file name

python3 bridge/figma_bridge.py exec examples/probe.js
# → current file, page, pages and selection
```

If Figma is not available, you can still verify the bridge itself with the fake plugin:

```bash
# terminal A                      # terminal B
python3 tools/fake_plugin.py      python3 bridge/figma_bridge.py exec examples/probe.js
```

## Use it with your agent

### Option A — paste the agent prompt (easiest)

Give your agent [`examples/agent-prompt-zh.txt`](examples/agent-prompt-zh.txt) or
[`examples/agent-prompt-en.txt`](examples/agent-prompt-en.txt), or point it at
[`docs/agent-guide.md`](docs/agent-guide.md). The agent then knows the endpoints and
the “read first, change small, verify, ask before destructive edits” workflow.

### Option B — let the agent use the CLI

```bash
python3 bridge/figma_bridge.py status
python3 bridge/figma_bridge.py exec examples/probe.js
echo 'return figma.currentPage.name' | python3 bridge/figma_bridge.py exec -
python3 bridge/figma_bridge.py export 12:34 out.png --scale 2
```

### Option C — let the agent call the HTTP API

```bash
# status
curl -s http://127.0.0.1:9223/status

# execute Plugin API code (wrapped in an async function; use `return`)
curl -s -X POST http://127.0.0.1:9223/exec \
  -H 'Content-Type: application/json' \
  -d '{"code": "return figma.root.name", "timeout": 30000}'

# export a node as PNG (base64 in the response)
curl -s -X POST http://127.0.0.1:9223/export \
  -H 'Content-Type: application/json' \
  -d '{"nodeId": "12:34", "format": "PNG", "scale": 1}'
```

Full details: [`docs/http-api.md`](docs/http-api.md). Client patterns (shell agents, HTTP tools, MCP-native clients): [`docs/integrations.md`](docs/integrations.md).

## API at a glance

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Discovery + liveness for the plugin; also usable by agents |
| GET | `/status` | Same as `/health` plus connected files/pages |
| POST | `/exec` | `{"code": "...", "timeout": 30000, "file": "optional"}` → run Plugin API code |
| POST | `/export` | `{"nodeId": "1:23", "format": "PNG|JPG|PDF|SVG", "scale": 1}` |

`/exec` body code runs in the Figma plugin sandbox, wrapped in an async function:
`await` works at the top level and the value you `return` comes back in
`{"ok": true, "result": ...}`. It is **not Node** — no `require`, `fetch`, or DOM;
only `figma.*` and standard JavaScript.

## How it works

The Figma plugin can only receive commands through its own UI iframe, so external
processes need a WebSocket peer that behaves like the MCP server:

1. The plugin probes `http://localhost:9223–9232/health`. Any server returning
   `{"status":"ok","version":"…","clients":N}` is considered its bridge.
2. It opens a WebSocket to that port and reports the current file.
3. The bridge forwards `{"id","method":"EXECUTE_CODE","params":{"code","timeout"}}`;
   the plugin evaluates the code and replies `{"id","result":{"success",…}}`.
4. The bridge exposes the same capability to agents over simple local HTTP, plus a CLI.

Deep dive: [`docs/architecture.md`](docs/architecture.md).

## Examples

| File | What it shows |
|---|---|
| [`examples/probe.js`](examples/probe.js) | Read-only: file, pages, current page, selection |
| [`examples/create_frame.js`](examples/create_frame.js) | Create a frame + text layer |
| [`examples/edit_text.js`](examples/edit_text.js) | Load a font and replace text |

```bash
python3 bridge/figma_bridge.py exec examples/create_frame.js
```

## Repository layout

```
Figma_bridge/
├── plugin/                  Figma development plugin (from figma-console-mcp, MIT)
├── bridge/                  Python bridge server + CLI (this project)
│   ├── figma_bridge.py
│   ├── run.command          macOS launcher
│   └── run.bat              Windows launcher
├── examples/                Plugin API snippets + agent prompts
├── tools/fake_plugin.py     Simulated plugin for tests / no-Figma debugging
├── tests/                   Protocol tests (unittest)
├── docs/                    Agent guide, HTTP API, architecture, integrations, troubleshooting, development
├── third_party/             Upstream license
├── LICENSE                  MIT (this project)
└── NOTICE.md                Attribution for the bundled plugin
```

## Security

- The bridge listens on loopback only (`127.0.0.1` and `::1`); it does not open a firewall port.
- `/exec` can run **arbitrary Figma Plugin API code** against the open file, including deleting
  layers. Only connect agents you trust; do not expose the port through tunnels or proxies.
- There is no authentication by design (local tool). Run it on your own machine, in your own session.
- Shared files may contain confidential or brand-sensitive content — check before exporting.

See [`SECURITY.md`](SECURITY.md).

## Troubleshooting

Quick checks:

- Plugin says *“Looking for your AI app…”* → the bridge is not running, or the port is occupied. Check the terminal running `figma_bridge.py`.
- `python3: command not found` → install Python 3.9+ (macOS: `xcode-select --install`).
- Menu has no **Development** → use the **Figma Desktop app**, not the browser editor.
- `No Figma plugin connected` → open **Plugins → Development → Figma Desktop Bridge** in Figma.
- `Execution timed out after 30000ms` → split the work; many `loadFontAsync` calls are the usual cause.

Full FAQ: [`docs/troubleshooting.md`](docs/troubleshooting.md).

## Development

```bash
python3 -m unittest discover -s tests -v
```

Tests start the real bridge, connect `tools/fake_plugin.py`, and exercise health,
status, exec, export, CLI and disconnect handling — no Figma needed.

See [`docs/development.md`](docs/development.md) for internals, manual testing,
updating the bundled plugin, and the release checklist.

## Credits & license

- **Bundled plugin** — from [`figma-console-mcp`](https://github.com/southleft/figma-console-mcp)
  by [Southleft](https://github.com/southleft), MIT License (v1.40.9, unmodified).
  See [`NOTICE.md`](NOTICE.md) and [`third_party/figma-console-mcp/LICENSE`](third_party/figma-console-mcp/LICENSE).
- **Bridge, CLI, docs, tests** — MIT License, this project.

Not affiliated with Figma, Inc. or with the figma-console-mcp project.

---

If you need the full MCP tool set (design tokens, variables, components, version
diffs, FigJam, Figma Slides…), use the upstream MCP server instead. This project is
deliberately a minimal, dependency-free bridge for agents that can speak HTTP or run
a command.
