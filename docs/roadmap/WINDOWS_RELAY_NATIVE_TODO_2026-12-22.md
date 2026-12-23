# Windows Relay native relay to-do — 2026-12-22

**Written:** 2026-12-22 20:33 PST (2026-12-23T0433Z). **Branch:** written on `fix/pce18-native-send-smart-scroll-20261215` at `b030613`, merged into `main` at `aaed995` on 2026-12-22. Branch policy from 2026-12-22 21:49 PST: work on `main` only, pull from `main`, no work branches. **Rule:** time is the source of truth. Where this file and an older dated file disagree, the newer date wins, and a claim is only as current as its stamp.

This is the top-of-list work for the native desktop relay (foreground app, UI Automation, cmd/PowerShell/Python). It replaces nothing by deletion. The 2026-10-09 backlog is Firefox/ChatGPT-browser era and is marked superseded for the native path. This file is kept in the repo, not in GitHub issues.

Labels: **observed** = seen on the PC or in the repo today. **code** = read in source, not run live. **inferred** = reasoning, not proven. **unknown** = not checked.

## Top of the list (open)

1. **Live qualification b to f.** Each needs a fresh canary packet shown in the app, with the operator at the screen.
   - b: packet appears while another window is in front, then the operator switches to it. Must not run. Evidence line: `NATIVE_FOREGROUND_CHANGED_BASELINE=`.
     - **2026-12-22 22:40 PST, live, runner pid 35988 (code at `26038ec`): did NOT pass.** Packet `CLAUDE-RELAY-TEST-20261222-004` was posted while the operator was meant to be in Firefox. It ran 3 to 4 seconds later (06:40:50Z), and the runner log `native-runner-2026-12-22-223038.log` has no `NATIVE_FOREGROUND_CHANGED_BASELINE` line. Observed. Whether the operator was really in Firefox is not proven.
     - Likely cause (inference, from `read_scan_with_window` and the loop): the window handle is only tracked on a successful read. If the other window is not readable (no foreground app found, or no document text), the read is discarded as not ready and the last handle stays Claude's. Returning to Claude then looks like no switch, so a packet that arrived meanwhile runs. Fix: track the foreground handle on every pass, readable or not, and rebaseline on any change.
   - c: packet shown in a terminal (cmd, PowerShell, Windows Terminal, OpenConsole) is not read.
   - d: packet shown in Notepad never gets Enter or Send.
   - e: restart the relay with an old packet still on screen. No replay.
   - f: composer holding an unrelated draft. Result is held, not sent over it.
2. **HUD after the 2026-12-22 restart.** CC did not confirm the HUD is running. unknown.
3. **Swallowed command risk.** The HUD's own Python window is not on the exclusion list, so clicking it may count as a window switch, and a packet that arrived meanwhile is baselined as context. inferred, not reproduced. Fix: ignore the HUD process in the foreground-change check, then run check b.
4. **Journal cap breaks "never re-execute an ID".** `windows_relay.py` removes the oldest processed IDs once there are more than 500, and the native relay reuses that journal. Observed: 102 processed IDs on 2026-12-22, so the cap has not been reached. Once it is, an evicted ID's packet still on screen would run again. code.
5. **Same-window conversation switch is not re-baselined.** Known gap, deferred by the Director. Scope when taken up: any code output or chat field.
6. **Behavioral test for the runner loop.** Loop wiring is only checked by source order. Add a test that drives the loop through a window switch.
7. **Smart Scroll must follow code output only, and only in the window in front.** Requirement (the Director, 2026-12-22 22:25 PST):
   - It scrolls only while a command packet is being written, from its opening tag to its closing tag, so the scanner can read the whole block. No packet being written, no scrolling.
   - It is not a timer. No scrolling on prose, on a visible "Stop" control alone, or for a fixed grace period.
   - If the operator clicks another window, it stops and does not scroll that window or the old one.
   - Current code (read 2026-12-22, `Follow-ChatGPT-DesktopGeneration.ps1`, `Invoke-FollowPass`): scrolls while any generation control is visible, or any transcript text was added, or within 2400 ms of either. The only stop is the closing tag. Not packet-gated.
   - Evidence 2026-12-23 (`PCE18_SMART_SCROLL_EVIDENCE_2026-12-23.md`): the Claude app exposes 2 Document controls and 112 Text nodes, no "Stop generating" and no "Scroll to bottom" button. The transcript reader only accepts Document controls, and treats two equally good documents as ambiguous (inference: it may be blind in Claude).
   - **2026-12-22 22:44 PST, live, code at `26038ec`: Smart Scroll did NOT scroll.** Packet `CLAUDE-RELAY-TEST-20261222-005` (about 15,000 characters, 200 lines) was written into the Claude app in front. The operator saw no scrolling. Observed by the operator. The packet itself was detected and ran once without FORCE READ (it failed only because the cmd command line limit is 8191 characters). The worker's status at 22:38 showed `packet_open: false`, `tail_mode: TRANSCRIPT_READ`, 2 transcript candidates. Cause not yet found.
   - **2026-12-22 22:50 PST, live, code at `26038ec`: packet 006 (100 lines, 5,623-character command).** Detected without FORCE READ, read in full, ran once, result delivered back with a receipt (observed). The whole block was read (inference from the rules: the scanner needs valid JSON and the closing tag). Smart Scroll result for 006: not stated by the operator yet, so unknown. `stdout` was empty because `cmd /c` ran only the first line of `command_lines`; the final echo never ran. A multi-line `cmd` packet must put its echo first, or use one `command` string.
   - Needed to find it: a per-pass trace log for Smart Scroll (time, foreground handle, tail changed, packet_open, action chosen, result of the scroll call), written to a dated file under `GPTWindowsRelayDesktop\logs`, so a failed run can be read afterwards without a person watching.
   - Test packet rule learned: a packet's command must stay under 8191 characters for `cmd`, even though the relay accepts up to 20000.
   - Not yet changed. Needs a Windows run: the state-machine test needs PowerShell, which the author did not have.
8. **Naming and doc authority.** See `docs/audits/AUDIT_2026-12-22_DOCUMENT_NAMES_AND_AUTHORITY.md`.

## Accepted risk (the Director, 2026-12-22)

With Auto Read on, any valid packet visible in any non-excluded foreground app executes. The origin of the text is not verified. An optional operator-chosen app allowlist was offered and not requested.

## Requirements check against the code (2026-12-22)

| Requirement (the Director) | Status |
| --- | --- |
| Auto Read scans any foreground app | code yes. Live: packets 001 and 003 ran in the Claude app (observed). |
| Reads only the foreground window | code yes (`GetForegroundWindow`). Live: not tested against a background window. |
| Terminals and editors never read | code yes, one shared list, equality tested. Live: pending (c, d). |
| Auto-Send works in any chat app | Live: result delivered into the Claude chat with a receipt for 003 (observed). |
| Receipt watchdog works in any app | Live: receipt confirmed for 003 (observed). Other apps: unknown. |
| Smart Scroll works in any app | code changed. Live: unknown. |
| Never re-execute an ID | code duplicate check. Cap gap in item 4. |
| Result never sent over an unrelated draft | observed held on 001 earlier ("composer has existing draft"). Check f still to repeat. |
| Running code is the pushed code | observed: runner pid 9108 hash equals the checked-out file (2026-12-22 20:26 PST). |

## 2026-10-09 backlog, checked against the native code

| Old item | Native-relay status on 2026-12-22 |
| --- | --- |
| P0 non-atomic lookup then reserve | code: lookup then reserve, run by one owner under a singleton runner lock, so the race is narrow. Not proven by a test. |
| P0 500-entry eviction | still present. See item 4. |
| HUD buttons START, STOP, RESTART, OFF, KILL | code present. Also FORCE READ, FORCE CLEAR, GO, SELECT OUTPUT. |
| HUD RETRY | not present (no match in `hud.py`). |
| FORCE must re-inspect without clearing IDs | FORCE READ exists. Behavior not re-verified today. |
| Firefox XPI, loaded-extension identity, G26/G27 endurance, Chrome consumer missions | Firefox-era. Not re-evaluated here. unknown for the native path. |

## Not done in this pass

No Windows tests were run by the author of this file. CC reported 720 passing on Windows at `f131fb2` (reported, not verified here).
