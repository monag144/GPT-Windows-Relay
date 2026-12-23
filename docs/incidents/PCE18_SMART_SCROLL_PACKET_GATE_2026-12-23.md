# PCE18 Smart Scroll packet gate: change and restart log

**Date:** 2026-12-23 (America/Los_Angeles)
**Branch:** `main`. Requirement: `docs/roadmap/WINDOWS_RELAY_NATIVE_TODO_2026-12-22.md`, item 7.

## Change (commit 26038ec, on main)

- Smart Scroll scrolls only while a command packet is open: an opening tag is in the transcript and its closing tag is not yet.
- Removed as triggers: the visible Stop control alone, any new text, and the 2400 ms grace timer.
- Closing tag: reveal the end once, then stop.
- Window change: stop at once. A packet already open in the new window is not followed until it has closed.
- Stall guard: a packet unchanged for 6 s is not followed.
- The status file now records `packet_open`.

## Tests (observed, Windows)

- Full suite: 721 tests, all passing (four parallel parts).
- PowerShell parser: all `.ps1` files in `windows-relay\tools` parse with 0 errors.
- Smart Scroll state machine, run in PowerShell: prose with a Stop control does not scroll; an open packet scrolls each pass; the closing tag reveals once; a stalled packet stops; a window change stops and suppresses the new window; the background app is not scrolled; the probe is read-only; the packet detector handles open, closed, prose and stray closing tags.

## Restart (observed)

- Runner pid 35988 (launcher 18920): `runner_source_sha256` `c04c5dc2c3ff4a56d968ffede168b869b825b8c889a43d78db78076929b6b0c5` = the checked-out `desktop_native_relay.py`.
- Smart Scroll worker pid 8496 started 22:30:38 and writes `packet_open`, so it runs the new script. Its file SHA-256 is `7588b5ee999059af771cdb7901b92e7b884d79f3bac87a9545fb7d8dc64905d1`.
- Flags: Auto Read, Auto Send, Smart Scroll and Armed are all on.
- Log: `C:\Users\p0pe0\AppData\Local\GPTWindowsRelayDesktop\logs\native-runner-2026-12-22-223038.log` (outside the repo).
- HUD: running (one visible window).

## Not done

- Item 1, evidence during a long reply and during a packet being written: not captured. Needs a person to start a streaming reply.
- Item 4, the transcript reader in Claude: NOT changed. Still reads only Document controls. Last check showed `tail_mode=NO_DOCUMENT` while the foreground window was the Claude desktop app.
- Live tests: prose reply (no scroll), packet (scrolls to its closing tag), click away mid-packet (stops). Need a person at the screen.
