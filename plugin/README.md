# Bundled Figma plugin

This folder contains the **Figma Desktop Bridge** development plugin, copied
**unmodified** from the upstream [`figma-console-mcp`](https://github.com/southleft/figma-console-mcp)
package.

| File | Purpose |
|---|---|
| `manifest.json` | Figma plugin manifest (import this file) |
| `code.js` | Plugin sandbox: has the `figma.*` API |
| `ui.html` | UI iframe: owns the WebSocket connection |
| `.version` | Upstream package version (`1.40.9`) |

## Import (end user)

Figma Desktop → **Plugins → Development → Import plugin from manifest…** →
select `plugin/manifest.json`.

## Source & license

- Upstream project: <https://github.com/southleft/figma-console-mcp>
- License: MIT — see [`../third_party/figma-console-mcp/LICENSE`](../third_party/figma-console-mcp/LICENSE)
  and [`../NOTICE.md`](../NOTICE.md).
- Versions newer than `1.40.9` may change the protocol; see
  [`../docs/development.md`](../docs/development.md) for the update recipe.

This plugin is the same binary used by upstream MCP server. The rest of this
repository (the Python bridge, CLI, docs, tests) is independent.
