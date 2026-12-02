# Development

## Requirements

- Python 3.9+ (standard library only)
- Optional: Figma Desktop for real end-to-end testing
- Git

No `requirements.txt`, no virtualenv needed for the bridge or tests.

## Run the tests

```bash
python3 -m unittest discover -s tests -v
```

The suite starts the real bridge on a free port, connects `tools/fake_plugin.py`,
and checks:

- `/health` payload shape and capabilities;
- `/status` with and without a plugin;
- `/exec` success and error paths;
- `/export` (PNG signature, MIME);
- CLI `status`;
- disconnect cleanup (pending requests fail, `clients` drops to 0).

Runtime is under a second. No Figma is needed. CI runs the same command on Linux,
macOS and Windows (see `.github/workflows/tests.yml`).

### Manual test with fake plugin

```bash
# terminal A
python3 bridge/figma_bridge.py serve --verbose
# terminal B
python3 tools/fake_plugin.py
# terminal C
python3 bridge/figma_bridge.py status
python3 bridge/figma_bridge.py exec examples/probe.js
python3 bridge/figma_bridge.py export 1:2 /tmp/fake.png
```

### Manual test with real Figma

1. Import `plugin/manifest.json` in Figma Desktop (once).
2. Start the bridge.
3. Open the plugin; confirm `status` shows `pluginConnected: true` and your file.
4. `exec examples/probe.js` → real file/pages/selection.
5. `exec examples/create_frame.js` → a frame appears in Figma.
6. `export <frame id>` → open the PNG and compare.
7. Close the plugin window → `status` shows `clients: 0`; reopen → reconnects.

## Code map

`bridge/figma_bridge.py` (single file, ~700 lines):

| Area | Responsibilities |
|---|---|
| WebSocket helpers | RFC 6455 handshake, frame encode/decode, ping/pong/close |
| `PluginConnection` | one plugin session; `call()` request/response correlation, timeouts, file info |
| `BridgeCore` | registry of sessions; `pick(file)`; `/status` payload; `exec_code()` |
| HTTP handling | request parser, routes, JSON responses, CORS, body limits |
| `serve()` | port fallback, IPv4/IPv6 listeners, banners, signals |
| CLI | `status`, `wait`, `exec`, `export`, port discovery |

Design rules:

- standard library only;
- no disk state;
- errors must be actionable (tell the user which window to open / what to split);
- the plugin-facing protocol is a compatibility contract — do not "improve" it.

Protocol details and diagrams: [`architecture.md`](architecture.md).

## Updating the bundled plugin

`plugin/` is copied unmodified from the upstream npm package. To update:

```bash
# 1. fetch the latest upstream package
npm pack figma-console-mcp@latest --pack-destination /tmp
mkdir -p /tmp/fcm && tar -xzf /tmp/figma-console-mcp-*.tgz -C /tmp/fcm

# 2. replace the three plugin files
cp /tmp/fcm/package/figma-desktop-bridge/manifest.json plugin/
cp /tmp/fcm/package/figma-desktop-bridge/code.js       plugin/
cp /tmp/fcm/package/figma-desktop-bridge/ui.html       plugin/
cp /tmp/fcm/package/LICENSE third_party/figma-console-mcp/LICENSE

# 3. record the version (package.json -> .version)
python3 -c "import json;print(json.load(open('/tmp/fcm/package/package.json'))['version'])" > plugin/.version
```

Then:

- run the tests (they use a simulated plugin and are independent of the plugin
  version, but check health/exec assumptions in `tools/fake_plugin.py` if the
  protocol changed);
- do a real-Figma smoke test (probe + create frame + export);
- update the version references in `README.md`, `README.zh-CN.md`, `NOTICE.md`;
- commit with a message like `chore: update bundled plugin to vX.Y.Z`.

If upstream changes the WebSocket protocol (message names, health payload, result
shape), update `PluginConnection.handle_message`, `unwrap_execute` and the fake
plugin accordingly.

## Release checklist

1. Bump `VERSION` in `bridge/figma_bridge.py`.
2. Update `CHANGELOG.md`.
3. `python3 -m unittest discover -s tests -v` passes.
4. Real-Figma smoke test passes.
5. `git tag vX.Y.Z && git push --tags`.
6. (Optional) attach a zip of the repo to the GitHub release for non-git users.

## Style

- Python 3.9-compatible syntax, `%`-style formatting in log/error strings.
- Keep the CLI dependency-free and usable from any shell.
- Prefer small, explicit functions; avoid clever abstractions in the socket layer.
- Log lines start with `[bridge]` / `[exec]`; keep the startup banner stable
  (agent docs and tests assume its content conceptually, not literally).
