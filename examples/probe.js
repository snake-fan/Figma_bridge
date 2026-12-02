// Read-only probe: run with
//   python3 bridge/figma_bridge.py exec examples/probe.js
const pages = figma.root.children.map((p) => ({ id: p.id, name: p.name, children: p.children.length }));
return {
  file: figma.root.name,
  fileKey: figma.fileKey || null,
  editorType: figma.editorType,
  page: figma.currentPage.name,
  pages,
  selection: figma.currentPage.selection.map((n) => ({ id: n.id, name: n.name, type: n.type })),
};
