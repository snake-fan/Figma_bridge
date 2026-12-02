# Agent guide — using the Figma bridge

This document is written for an AI agent. The human has the Figma Desktop app open
with the **Figma Desktop Bridge** plugin, and has started the local bridge. Your job
is to read and edit the Figma document through the bridge.

## 1. Connection check (always do this first)

```bash
curl -s http://127.0.0.1:9223/status
```

| Result | What to do |
|---|---|
| `"pluginConnected": true` | Proceed. Check the file/page names to confirm the right document. |
| `"clients": 0` / `"pluginConnected": false` | Ask the human to open **Plugins → Development → Figma Desktop Bridge** in Figma Desktop. Poll again once. Do not pretend to edit. |
| Connection refused | The bridge isn't running. Ask the human to run `python3 bridge/figma_bridge.py serve` (or the launcher). |
| Port 9223 not the bridge | Probe 9224–9232, or run `python3 bridge/figma_bridge.py status`, which discovers the port. |

The `/status` payload contains `plugins[].file.fileName`, `fileKey` and
`currentPage`. Use them to confirm the target file with the human before writing.

## 2. Execute code

```bash
curl -s -X POST http://127.0.0.1:9223/exec \
  -H 'Content-Type: application/json' \
  -d '{"code": "return figma.root.name", "timeout": 30000}'
```

Response:

```json
{"ok": true, "result": "My Deck", "fileContext": {"fileName": "My Deck", "fileKey": "abc123"}}
```

Rules:

- `code` is **JavaScript string** executed in the Figma plugin sandbox.
- It is wrapped in an async function: top-level `await` works, and you must `return`
  the value you want to observe. No `return` → `null`.
- It is **not Node**: no `require`, `fs`, `fetch` to arbitrary URLs, no DOM.
  Only `figma.*` and standard JavaScript.
- Use `console.log` only for debugging in Figma; its output is not returned to you.
- Do one focused change per call. Keep `return` values small (ids, names, counts).
- Before editing text, load the font: `await figma.loadFontAsync({family, style})`.
- Document access is `dynamic-page`: prefer `await figma.getNodeByIdAsync(id)`.
- Files can be large; asking for "all nodes" in a big file will time out. Filter with
  `figma.currentPage.findAll(...)` and cap the result.

### Read examples

```js
// file + pages
return {
  file: figma.root.name,
  page: figma.currentPage.name,
  pages: figma.root.children.map(p => ({ id: p.id, name: p.name, children: p.children.length })),
};
```

```js
// selection
return figma.currentPage.selection.map(n => ({ id: n.id, name: n.name, type: n.type }));
```

```js
// find nodes by name / type
const hits = figma.currentPage.findAll(n => n.type === 'FRAME' && n.name.includes('Cover'));
return hits.slice(0, 20).map(n => ({ id: n.id, name: n.name, w: n.width, h: n.height }));
```

```js
// inspect a node
const node = await figma.getNodeByIdAsync('12:34');
return { id: node.id, name: node.name, type: node.type, x: node.x, y: node.y,
         width: node.width, height: node.height, children: node.children.length };
```

### Write examples

```js
// create a frame + text
await figma.loadFontAsync({ family: 'Inter', style: 'Regular' });
const frame = figma.createFrame();
frame.name = 'Agent frame';
frame.resize(800, 450);
frame.fills = [{ type: 'SOLID', color: { r: 0.96, g: 0.9, b: 0.79 } }];
const text = figma.createText();
text.fontName = { family: 'Inter', style: 'Regular' };
text.characters = 'Hello from the agent';
text.fontSize = 40;
frame.appendChild(text);
text.x = 40; text.y = 40;
return { frameId: frame.id, textId: text.id };
```

```js
// edit text (font must be loaded first)
const node = await figma.getNodeByIdAsync('12:34');
if (!node || node.type !== 'TEXT') throw new Error('Not a text node');
const font = node.fontName === figma.mixed
  ? { family: 'Inter', style: 'Regular' }
  : node.fontName;
await figma.loadFontAsync(font);
node.characters = 'New copy';
return { id: node.id, characters: node.characters };
```

```js
// move / resize
const node = await figma.getNodeByIdAsync('12:34');
node.x += 40;
node.resize(node.width * 1.5, node.height * 1.5);
return { id: node.id, x: node.x, w: node.width };
```

## 3. Verify visually

Export the node you changed and look at the image (or tell the human the path):

```bash
curl -s -X POST http://127.0.0.1:9223/export \
  -H 'Content-Type: application/json' \
  -d '{"nodeId": "12:34", "format": "PNG", "scale": 1}'
```

The response includes `base64`. Decode it to a PNG file and inspect it. The CLI does
this in one step:

```bash
python3 bridge/figma_bridge.py export 12:34 out.png --scale 2
```

## 4. CLI (preferred when you work through shell commands)

```bash
python3 bridge/figma_bridge.py status
python3 bridge/figma_bridge.py exec script.js            # code in a file
echo 'return figma.currentPage.name' | python3 bridge/figma_bridge.py exec -
python3 bridge/figma_bridge.py exec script.js --out result.json
python3 bridge/figma_bridge.py export 12:34 out.png --scale 2
python3 bridge/figma_bridge.py wait --timeout 60         # block until plugin connects
```

`exec` prints the full JSON response; `--out` saves it and prints a summary.
`wait` is useful after asking the human to open the plugin.

## 5. Multiple open files

`/status` lists every connected file. Target one explicitly:

```json
{"code": "return figma.currentPage.name", "file": "My Deck"}
```

Without `file`, the most recently connected session receives the request — always
confirm the `fileContext` in the response when several files are open.

## 6. Recommended workflow

1. **Orient** — `/status`; confirm file/page with the human if unsure.
2. **Probe** — read selection, page children, target node ids, available fonts.
3. **Change one thing** — small `exec`, return ids/counts.
4. **Verify** — `/export` the affected node (PNG) and inspect it.
5. **Iterate** — repeat 3–4; avoid re-running large scripts.
6. **Destructive operations** — duplicating, deleting many layers, overwriting a whole
   page: ask the human first. Offer to duplicate the page/file as a backup.
7. **Report** — summarize what changed, where (page/node ids), and how it was verified.

## 7. Errors and how to react

| Response | Meaning | Action |
|---|---|---|
| `No Figma plugin connected…` | Plugin window closed or file switched | Ask human to open the plugin; retry after `wait`. |
| `timed out waiting for Figma after N ms` | Code ran longer than timeout | Split into smaller calls; reduce font loads; raise `timeout` (≤600000). |
| `Execution timed out after N ms` | Plugin-side race expired | Same as above. |
| `Node not found: 12:34` | Wrong id / different page | Re-query `figma.currentPage.children` or use `figma.root` traversal; check page. |
| `Cannot call with documentAccess: dynamic-page` | Sync API used where async is required | Use the `…Async` variant (`setReactionsAsync`, `getNodeByIdAsync`, …). |
| `Missing font` | Font not loaded / unavailable | `loadFontAsync`; fall back to `Inter`. |
| `ok:false` with Figma error text | Plugin API rejected the code | Fix the code; do not retry blindly. |
| Huge/slow response | Returned too much data | Return ids/names; export images separately. |

## 8. Safety

- `/exec` can modify or delete the open document. Treat it as the human's own hands:
  no destructive action without explicit approval.
- Never fetch or run code from untrusted sources through `/exec`.
- Don't expose the bridge port through tunnels/proxies.
- Shared files may contain confidential content; don't export more than needed.

## 9. Copy-paste system prompt for the human

```
You can operate my open Figma file through a local bridge.

- Check: GET http://127.0.0.1:9223/status  (pluginConnected must be true)
- Run:   POST http://127.0.0.1:9223/exec  {"code": "...", "timeout": 30000}
         code = Figma Plugin API JavaScript, wrapped in an async function.
         Top-level await is allowed; you must `return` the value you want back.
         It is not Node: only figma.* and standard JS.
- Image: POST http://127.0.0.1:9223/export {"nodeId":"12:34","format":"PNG","scale":1}
- CLI:   python3 bridge/figma_bridge.py status | exec file.js | export 12:34 out.png

Workflow: confirm file → read-only probe → one small change per call →
export a PNG to verify → ask before deleting or overwriting many layers.

If the port 9223 does not answer, run `python3 bridge/figma_bridge.py status`
(it discovers ports 9223–9232) and use the port it reports.
```
