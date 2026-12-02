# Figma Agent Bridge

**让任何 AI agent 直接读写你正在编辑的 Figma 文件 —— 不用 Node、不用 npm、不用配 MCP。**

[English README →](README.md)

![tests](https://github.com/snake-fan/Figma_bridge/actions/workflows/tests.yml/badge.svg)

---

## 这是什么

Figma 的 **Desktop Bridge** 插件允许外部程序在你打开的 Figma 文件里执行 Plugin API
代码。它默认需要配合 [`figma-console-mcp`](https://github.com/southleft/figma-console-mcp)
的 Node 服务和 MCP 客户端使用——对只想“让 agent 帮我改图”的人来说，安装步骤偏重。

这个项目保留原插件，把服务端换成一个**零依赖的本地 Python 桥**：

```
┌──────────────────┐   HTTP/JSON    ┌────────────────────┐   WebSocket    ┌────────────────────┐
│  你的 agent       │ ─────────────▶ │  figma_bridge.py   │ ─────────────▶ │  Figma 桌面版      │
│  Claude Code /    │  /status       │  127.0.0.1:9223    │  EXECUTE_CODE  │  + Desktop Bridge  │
│  Cursor / Codex / │  /exec         │  仅本机回环         │  JSON-RPC      │  插件              │
│  DSH / 任意脚本    │  /export       │                    │                │                    │
└──────────────────┘                └────────────────────┘                └─────────┬──────────┘
                                                                                    │
                                                                          你打开的 Figma 文件
```

也带命令行工具，所以“只会跑 shell 命令”的 agent 也能用：

```bash
python3 bridge/figma_bridge.py exec my_script.js
python3 bridge/figma_bridge.py export 12:34 截图.png --scale 2
```

## 功能

- **无第三方依赖** — 只用 Python 标准库（3.9+），不需要 Node/npm/MCP。
- **适配任何 agent** — 能发 HTTP 请求或执行命令即可。
- **完整 Plugin API** — 不是阉割版工具集：agent 直接写 Figma Plugin API 的 JavaScript，支持 top-level `await`。
- **可读可写** — 查页面/选区、建画板、加文字、改图层、加载字体、导出。
- **可视化自查** — 任意节点可导出 PNG/JPG/PDF/SVG（base64），agent 可以看渲染结果再继续改。
- **多文件支持** — 多个 Figma 文件同时打开插件时会建立多条连接；用 `"file": "文件名"` 指定目标。
- **自动找端口** — 依次尝试 `9223–9232`；CLI 自动发现，不用记端口。
- **IPv4 + IPv6 回环** — 无论浏览器把 `localhost` 解析成哪个栈都能连上。
- **只监听本机** — 绑定 `127.0.0.1` / `::1`，不暴露到局域网/公网。
- **文档齐全** — agent 指南、HTTP API、架构、排查、示例。
- **带测试** — 用模拟插件跑协议测试；GitHub Actions 在 Linux/macOS/Windows 上跑。

## 环境要求

| 组件 | 要求 |
|---|---|
| Figma | **Figma 桌面版**（浏览器版没有开发插件入口） |
| Python | Python **3.9+**（macOS 可 `xcode-select --install`；Windows 到 [python.org](https://www.python.org/downloads/) 安装并勾选 *Add to PATH*） |
| 系统 | macOS / Windows / Linux |

不需要 `pip install`，不需要 `npm install`。

## 快速开始

### 1. 获取项目

```bash
git clone https://github.com/snake-fan/Figma_bridge.git
cd Figma_bridge
```

### 2. 导入 Figma 插件（只需一次）

1. 打开 **Figma 桌面版**，随便打开一个设计文件。
2. 菜单 **Plugins → Development → Import plugin from manifest…**
   （中文界面：**插件 → 开发 → 从 manifest 导入插件…**）
3. 选择项目里的 `plugin/manifest.json`。
4. Development 菜单中会出现 **Figma Desktop Bridge**。

### 3. 启动本地桥（每次使用前）

```bash
# macOS / Linux
python3 bridge/figma_bridge.py serve

# Windows
py -3 bridge\figma_bridge.py serve
```

或双击 `bridge/run.command`（macOS）/ `bridge/run.bat`（Windows）。

看到以下输出即成功：

```
Figma Agent Bridge v1.0.0
  server : http://127.0.0.1:9223
  plugin : Figma Desktop > Plugins > Development > Figma Desktop Bridge
  agent  : POST http://127.0.0.1:9223/exec  {"code": "return figma.root.name"}
  stop   : Ctrl+C
```

### 4. 在 Figma 里打开插件

菜单 **Plugins → Development → Figma Desktop Bridge**。插件会自动扫描
`localhost:9223–9232`，几秒内显示已连接。

### 5. 验证

```bash
python3 bridge/figma_bridge.py status
# → "pluginConnected": true，以及当前文件名

python3 bridge/figma_bridge.py exec examples/probe.js
# → 当前文件、页面、选区信息
```

没有 Figma 时也可以先自测桥（假插件）：

```bash
# 终端 A                              # 终端 B
python3 tools/fake_plugin.py          python3 bridge/figma_bridge.py exec examples/probe.js
```

## 让 agent 用起来

### 方式 A — 把提示词丢给 agent（最简单）

把 [`examples/agent-prompt-zh.txt`](examples/agent-prompt-zh.txt) 发给你的 agent，
或让它读 [`docs/agent-guide.md`](docs/agent-guide.md)。agent 会知道接口，以及
“先只读确认 → 小步修改 → 导出 PNG 自查 → 删除/覆盖前先问”的工作方式。

### 方式 B — 让 agent 用 CLI

```bash
python3 bridge/figma_bridge.py status
python3 bridge/figma_bridge.py exec examples/probe.js
echo 'return figma.currentPage.name' | python3 bridge/figma_bridge.py exec -
python3 bridge/figma_bridge.py export 12:34 out.png --scale 2
```

### 方式 C — 让 agent 调 HTTP API

```bash
# 状态
curl -s http://127.0.0.1:9223/status

# 执行 Plugin API 代码（包在 async 函数里，用 return 返回结果）
curl -s -X POST http://127.0.0.1:9223/exec \
  -H 'Content-Type: application/json' \
  -d '{"code": "return figma.root.name", "timeout": 30000}'

# 导出节点为 PNG（响应里是 base64）
curl -s -X POST http://127.0.0.1:9223/export \
  -H 'Content-Type: application/json' \
  -d '{"nodeId": "12:34", "format": "PNG", "scale": 1}'
```

完整接口：[`docs/http-api.md`](docs/http-api.md)。

## API 速查

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/health` | 插件自动发现/保活，也可给 agent 探活 |
| GET | `/status` | 同 `/health`，附当前连接的文件/页面 |
| POST | `/exec` | `{"code":"...","timeout":30000,"file":"可选"}` → 执行 Plugin API 代码 |
| POST | `/export` | `{"nodeId":"1:23","format":"PNG|JPG|PDF|SVG","scale":1}` |

`/exec` 里的代码在 Figma 插件沙箱里运行，被包进 async 函数：可以用 `await`，
必须 `return` 才会拿到结果。它**不是 Node**，没有 `require` / `fetch` / DOM，
只有 `figma.*` 和标准 JS。

## 工作原理

Figma 插件只能通过自己的 UI iframe 接收外部指令，所以必须有一个“像 MCP 服务一样”
的 WebSocket 对端：

1. 插件探测 `http://localhost:9223–9232/health`，返回
   `{"status":"ok","version":"…","clients":N}` 的才会被认作桥。
2. 插件连上该端口的 WebSocket，并汇报当前文件信息。
3. agent 调 `/exec`，桥转发
   `{"id","method":"EXECUTE_CODE","params":{"code","timeout"}}` 给插件；
   插件执行后回 `{"id","result":{...}}`。
4. 桥把结果以普通 JSON 返回给 agent，并提供 CLI。

更细的协议与设计见 [`docs/architecture.md`](docs/architecture.md)。

## 示例

| 文件 | 内容 |
|---|---|
| [`examples/probe.js`](examples/probe.js) | 只读：文件、页面、当前页、选区 |
| [`examples/create_frame.js`](examples/create_frame.js) | 创建画板 + 文字 |
| [`examples/edit_text.js`](examples/edit_text.js) | 加载字体并替换文字 |

```bash
python3 bridge/figma_bridge.py exec examples/create_frame.js
```

## 仓库结构

```
Figma_bridge/
├── plugin/                  Figma 开发插件（来自 figma-console-mcp，MIT）
├── bridge/                  Python 桥与 CLI（本项目）
│   ├── figma_bridge.py
│   ├── run.command          macOS 双击启动
│   └── run.bat              Windows 双击启动
├── examples/                Plugin API 示例 + agent 提示词
├── tools/fake_plugin.py     模拟插件（测试 / 无 Figma 调试）
├── tests/                   协议测试（unittest）
├── docs/                    Agent 指南、HTTP API、架构、集成、排查、开发文档
├── third_party/             上游许可证
├── LICENSE                  MIT（本项目）
└── NOTICE.md                内置插件的来源与署名
```

## 安全

- 桥只监听本机回环地址（`127.0.0.1` / `::1`），不会开防火墙端口。
- `/exec` 可以在当前 Figma 文件里执行**任意 Plugin API 代码**（包括删除图层）。
  只连接你信任的 agent；不要把端口通过隧道/代理暴露出去。
- 本工具按“本机单人使用”设计，没有鉴权。
- 分享/导出前注意文件里的隐私或品牌素材。

详见 [`SECURITY.md`](SECURITY.md)。

## 排查

- 插件一直显示 *“Looking for your AI app…”* → 桥没启动或端口被占；看终端日志。
- `python3: command not found` → 安装 Python 3.9+（macOS 可 `xcode-select --install`）。
- 菜单里没有 **Development** → 用 **Figma 桌面版**，浏览器版没有开发插件。
- agent 报 `No Figma plugin connected` → 在 Figma 里打开 **Plugins → Development → Figma Desktop Bridge**。
- `Execution timed out after 30000ms` → 拆分任务；大量 `loadFontAsync` 是常见原因。

完整 FAQ：[`docs/troubleshooting.md`](docs/troubleshooting.md)。

## 开发

```bash
python3 -m unittest discover -s tests -v
```

测试会启动真实桥、连接 `tools/fake_plugin.py`，覆盖 health、status、exec、export、
CLI、断线清理，不需要 Figma。

内部实现、手工测试、升级插件、发布流程见 [`docs/development.md`](docs/development.md)。

## 来源与许可

- **内置插件** — 来自 [`figma-console-mcp`](https://github.com/southleft/figma-console-mcp)
  （作者 [Southleft](https://github.com/southleft)，MIT License，v1.40.9，未修改）。
  见 [`NOTICE.md`](NOTICE.md) 与 [`third_party/figma-console-mcp/LICENSE`](third_party/figma-console-mcp/LICENSE)。
- **桥、CLI、文档、测试** — 本项目 MIT License。

与 Figma, Inc. 及 figma-console-mcp 项目无隶属关系。

---

如果你需要完整的 MCP 工具集（设计变量、组件、版本 diff、FigJam、Figma Slides……），
建议使用上游 MCP 服务。本项目刻意保持“极小、零依赖”，面向能发 HTTP 或跑命令的 agent。
