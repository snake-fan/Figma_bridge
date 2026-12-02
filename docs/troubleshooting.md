# Troubleshooting

Start with the three diagnostics below; they answer most questions.

```bash
python3 bridge/figma_bridge.py status          # bridge + plugin + file
python3 bridge/figma_bridge.py --version       # bridge version
cat plugin/.version                            # bundled plugin version
```

Enable verbose mode when starting the bridge to see executions and connections:

```bash
python3 bridge/figma_bridge.py serve --verbose
```

## Setup

### The Plugins menu has no “Development”

Use the **Figma Desktop app** (macOS/Windows). The browser editor does not allow
development plugins.

### `Import plugin from manifest…` fails

- Select exactly `plugin/manifest.json` (not `code.js`).
- If the plugin id is already imported from an older copy, remove it first
  (**Plugins → Development → Manage plugins…**) and import again.

### macOS: `run.command` cannot be opened

Gatekeeper quarantine. Either right-click → **Open**, or:

```bash
xattr -dr com.apple.quarantine .
chmod +x bridge/run.command bridge/figma_bridge.py
```

### `python3: command not found`

- macOS: `xcode-select --install`
- Windows: install from [python.org](https://www.python.org/downloads/) and tick
  **Add python.exe to PATH**; or use `py -3 bridge\figma_bridge.py serve`.
- Linux: install `python3` from your package manager (3.9+).

### The bridge starts on a port other than 9223

Something else uses 9223 (an old bridge, another dev server). The bridge falls back
through `9232`; the plugin scans all of them. Use `status` (it discovers the port) or
look at the startup banner.

### Two bridges / stale process

If a previous bridge is still running:

```bash
# macOS / Linux
pgrep -fl figma_bridge.py
pkill -f figma_bridge.py

# Windows (PowerShell)
Get-Process python | Where-Object {$_.Path -like "*python*"}
```

Then start one bridge only.

## Plugin does not connect

The plugin window shows **“Looking for your AI app…”** / no green state.

1. Is the bridge running? The terminal should print the banner and stay open.
2. Is the plugin open in Figma? **Plugins → Development → Figma Desktop Bridge**.
3. Check `/health` from a terminal:
   ```bash
   curl -sv http://127.0.0.1:9223/health
   ```
   Expect `{"status":"ok",...}`.
4. If 9223 fails, probe 9224–9232 (the bridge may have fallen back).
5. Toggle the plugin’s Pause/Resume if it has one, or close and reopen the plugin.
6. Corporate security software may block localhost WebSocket traffic; try another
   machine/network to isolate.

### Plugin connects, then disconnects

- Figma reloaded the plugin (file switch/reload) → reopen it.
- Bridge restarted → the plugin reconnects automatically within a few seconds
  (health discovery runs every 3–10 s).

### Multiple files

Every open file with the plugin creates a connection. `/status` lists them all.
Use `"file": "name"` on `/exec` to target one. If you see two `plugins` entries, that
is expected.

## Executing code

### `No Figma plugin connected…`

The bridge has no live plugin connection. Open the plugin window. If it is open,
close and reopen it, then re-check `status`.

### `Execution timed out after 30000ms` / `timed out waiting for Figma`

The bridge waits 30 s by default. Common causes:

- `loadFontAsync` called for many styles in one execution — load only what you need,
  or warm fonts in a first call.
- Huge loops over `figma.currentPage.findAll` in a big file — filter and cap.
- Exporting a very large node — give `/export` more time (`timeout`, default 120 s).

Split the work into smaller executions and pass a larger `timeout` if needed
(max 600000 ms).

### `Node not found`

- Node ids are per file and per page; IDs from another file never work.
- The node may have been deleted or you are on a different page. Re-query
  `figma.currentPage.children` (or use `figma.root` traversal).
- Use `await figma.getNodeByIdAsync(id)` — document access is `dynamic-page`.

### `Cannot call … with documentAccess: dynamic-page`

Use the async variant, e.g. `await node.setReactionsAsync([...])` instead of the sync
setter. Many newer Figma APIs are async-only.

### Font errors

```js
await figma.loadFontAsync({ family: 'Inter', style: 'Regular' });
```

Fonts must be loaded before creating/editing text. If a font is missing on the
machine, fall back to `Inter`. `node.fontName === figma.mixed` means a text node has
mixed styles; set ranges or normalise first.

### `figma.closePlugin()` disconnected everything

Never call it from bridge code: it terminates the plugin and drops the connection.
To reload, ask the human to reopen the plugin.

### Results are huge / context explodes

Return only ids, names, counts, short strings. Use `/export` for images instead of
returning base64 from `/exec`.

## Export

### `Node not found` from `/export`

Get a fresh node id via `/exec`; make sure it is on the current page. Some node types
(STICKY, CONNECTOR, widgets) do not support `exportAsync` — export a containing frame
instead.

### Export scale

Scale is clamped to `0.05–4`. Large frames at scale 4 produce very large PNGs and
may time out; use scale 1–2 for verification.

### SVG/PDF

`format: "SVG"` ignores `scale`. `format: "PDF"` exports a vector PDF of the node.

## CLI

### `Bridge is not running`

The CLI scanned 9223–9232 and found nothing. Start the bridge first.

### `--port` behavior

`status`, `exec`, `export`, `wait` accept `--port` to skip discovery. If omitted, the
CLI picks the first valid bridge in the range.

## Verbose logs

```bash
python3 bridge/figma_bridge.py serve --verbose
```

Logs plugin connection/disconnection, the connected file, and per-execution timing.

## Reporting a bug

Include:

- bridge version (`--version`) and `plugin/.version`;
- OS and Python version;
- output of `status` (redact file names if needed);
- the exact request/code and response/error;
- bridge startup log (with `--verbose` if possible).

Open an issue: <https://github.com/snake-fan/Figma_bridge/issues>
