# Examples

Run any example with the CLI (it discovers the bridge port automatically):

```bash
python3 bridge/figma_bridge.py exec examples/probe.js
python3 bridge/figma_bridge.py exec examples/create_frame.js
python3 bridge/figma_bridge.py exec examples/edit_text.js
```

| File | Type | What it does |
|---|---|---|
| `probe.js` | read-only | Returns the current file, pages, current page and selection. Good first call. |
| `create_frame.js` | write | Creates an 800×450 frame with a text layer and scrolls to it. |
| `edit_text.js` | write | Loads the font and replaces the characters of a TEXT node (edit the id first). |
| `agent-prompt-zh.txt` | prompt | Chinese system prompt for an AI agent. |
| `agent-prompt-en.txt` | prompt | English system prompt for an AI agent. |

Rules that apply to all code run through the bridge:

- it executes in the Figma plugin sandbox, wrapped in an async function;
- top-level `await` is allowed; **use `return`** for a result;
- it is not Node: no `require`, no `fetch`, no DOM — only `figma.*`;
- load fonts before creating/editing text;
- keep each execution small; use `bridge/figma_bridge.py export <nodeId> out.png`
  to verify visually.
