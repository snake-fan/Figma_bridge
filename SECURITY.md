# Security policy

## Threat model

This is a **local developer tool**. The trust boundary is “programs running as the
same OS user on the same machine”.

- The bridge listens only on loopback addresses (`127.0.0.1`, `::1`).
- There is **no authentication** and no TLS.
- `/exec` executes arbitrary Figma Plugin API code in the currently open file. It is
  equivalent to giving the caller the Figma user's edit permissions on that file.
- `/export` can render document content and return it as base64.

## Safe usage

- Run the bridge only on your own machine.
- Never expose the port via tunnels, reverse proxies, port forwarding, or a host
  other than loopback.
- Only connect agents and integrations you trust.
- Ask for human confirmation before destructive operations (deleting layers,
  replacing pages, bulk edits).
- Review exported content before sharing a file that contains confidential material.
- The bundled plugin's manifest restricts network access to `localhost:9223–9232`
  (plus the upstream cloud relay, which this project does not use).

## Reporting a vulnerability

Please open a private security advisory on GitHub:
<https://github.com/snake-fan/Figma_bridge/security/advisories/new>

Include steps to reproduce, affected version (`python3 bridge/figma_bridge.py --version`),
and your OS/Python version. Do not open a public issue for exploitable problems.
