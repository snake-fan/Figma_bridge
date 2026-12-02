// Edit a text layer by node id.
//
//   python3 bridge/figma_bridge.py exec examples/edit_text.js
//
// Replace the id first (find one with examples/probe.js or by selecting a text
// layer and returning figma.currentPage.selection[0].id).
const NODE_ID = 'REPLACE_WITH_TEXT_NODE_ID';
const NEW_TEXT = 'Edited by an agent';

const node = await figma.getNodeByIdAsync(NODE_ID);
if (!node) throw new Error('Node not found: ' + NODE_ID);
if (node.type !== 'TEXT') throw new Error('Node is not a TEXT node: ' + node.type);

const font = node.fontName === figma.mixed
  ? { family: 'Inter', style: 'Regular' }
  : node.fontName;
await figma.loadFontAsync(font);

node.characters = NEW_TEXT;
return { id: node.id, name: node.name, characters: node.characters };
