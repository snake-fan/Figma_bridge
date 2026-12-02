// Writes a small test frame into the open Figma file.
//   python3 bridge/figma_bridge.py exec examples/create_frame.js
await figma.loadFontAsync({ family: 'Inter', style: 'Regular' });
const frame = figma.createFrame();
frame.name = 'Agent test frame';
frame.resize(800, 450);
frame.x = 0;
frame.y = 0;
frame.fills = [{ type: 'SOLID', color: { r: 0.96, g: 0.9, b: 0.79 } }];
const text = figma.createText();
text.fontName = { family: 'Inter', style: 'Regular' };
text.characters = 'Hello from your agent';
text.fontSize = 48;
text.fills = [{ type: 'SOLID', color: { r: 0.35, g: 0.13, b: 0.45 } }];
text.x = 48;
text.y = 48;
frame.appendChild(text);
figma.viewport.scrollAndZoomIntoView([frame]);
return { id: frame.id, name: frame.name, x: frame.x, y: frame.y, width: frame.width, height: frame.height };
