# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and versions follow
[Semantic Versioning](https://semver.org/).

## [1.0.0] — 2026-12-02

Initial release.

### Added

- Local bridge (`bridge/figma_bridge.py`) speaking the Figma Desktop Bridge plugin
  protocol over WebSocket — Python standard library only.
- HTTP API on `127.0.0.1` (ports 9223–9232): `GET /health`, `GET /status`,
  `POST /exec`, `POST /export`.
- CLI: `serve`, `status`, `wait`, `exec`, `export` with automatic port discovery.
- IPv4 + IPv6 loopback listeners; port fallback; multi-file targeting.
- Exec timeouts, body-size limit, CORS, disconnect cleanup, verbose logging.
- Bundled upstream plugin v1.40.9 (MIT) with attribution.
- Agent guide, HTTP API reference, architecture notes, integrations, troubleshooting,
  development docs, examples and agent prompts (EN + 中文).
- Protocol test suite (`tests/`) with a simulated plugin.
- GitHub Actions test matrix (Linux, macOS, Windows; Python 3.9/3.12).
