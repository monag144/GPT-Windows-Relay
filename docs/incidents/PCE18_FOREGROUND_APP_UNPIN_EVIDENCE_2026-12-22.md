# PCE18 — Relay pinned to ChatGPT vs. any foreground app: evidence log
**Date:** 2026-12-22 (America/Los_Angeles; operator screenshot taken 17:45 local)
**Scope:** native relay command discovery, Auto-Send/recovery, receipt watchdog inspector, Smart Scroll and HUD focus buttons.
**Branch / tip at time of writing:** `fix/pce18-native-send-smart-scroll-20261215` @ `5de2bdc`.
**Logged by:** Claude, at the operator's request. Labels: **OBSERVED** = seen directly (screenshot, repo, test output). **INFERENCE** = reasoning, not confirmed. **UNKNOWN** = not checked. No root cause is asserted.

Screenshots contain private desktop/browser information; the raw image and the conversation text it shows are deliberately not reproduced here.

## Operator decisions (2026-12-22)

- Auto Read must scan **any foreground app**, not ChatGPT alone.
- Smart Scroll, the receipt watchdog and Auto-Send must work with any foreground app (Gemini, Claude, Grok, a custom API agent), not ChatGPT exclusively.
- Risk disclosed to and accepted by the operator: with Auto Read on, a valid packet visible in any foreground app (web page, email, chat) can run as a command because the text origin is unverified (`ORIGIN=UNVERIFIED_UIA_TEXT` in the scanner). An optional operator-chosen app allowlist was offered and **not** requested.

## Screenshot evidence

- OBSERVED: foreground app was the Claude desktop app; the relay HUD overlaid its top-right corner.
- OBSERVED HUD: `READY`; `Healthy • Queue 0`; `OWNER LOCK: N/A`; `Native ONLINE • ARMED`; `Delivery confirmed`; Auto Read **ON**, Auto Send **ON**, Scroll **ON**; "Start with Windows" checked; FOCUS FOR SEND / ABORT SEND greyed out.
- OBSERVED HUD output line: `Output: ChatGPT • live composer` while a non-ChatGPT app was foreground. SELECT OUTPUT and AUTO buttons present.
- OBSERVED last action: `PCE18-WINDOWS-RESULT-CANARY-20261222-002`, preview `echo PCE18_WINDOWS_RESULT_RETRY_OK`.
- INFERENCE: the output policy is `selected: ChatGPT` rather than `auto` (HUD label, plus sender code that treats a ChatGPT selection as the live ChatGPT composer). Not confirmed against `output-target.json`. Possible operator action: press AUTO on the HUD.
- OBSERVED: the foreground conversation displayed a complete-looking `[GPT_WINDOWS_ACTION]` packet (id prefix `punch-test-20261222-001`, shell `powershell`, a `command_b64` field). At screenshot time the queue was 0 and the last action was the canary above, so that packet had not run or appeared in the HUD.
- UNKNOWN: why it had not run. Candidate explanations, none confirmed: the running build still scans only ChatGPT; the packet was suppressed as a baseline item at arming; another gate rejected it.
- UNKNOWN: which build is actually running on the PC.

## Repo and test state

- OBSERVED: commits `b47b03d`, `aa00f68`, `5de2bdc` (2026-12-22 16:58–16:59) generalize the native scanner (`Watch-ChatGPT-ActionCandidates.ps1`) to the foreground app, excluding cmd / PowerShell / Windows Terminal.
- OBSERVED: commit `8696529` (2026-12-21) contained a corrupted `windows-relay/hud.py` (truncated tool output pasted into the file; `SyntaxError`). At `5de2bdc` `hud.py` parses (Python AST parse).
- OBSERVED: at `5de2bdc` these were still gated to the ChatGPT process: Auto-Send/recovery and background-draft search (`Send-Foreground-TextResult.ps1`, `Test-ChatGPTSubmissionTarget`), the receipt watchdog's inspector (`Inspect-PendingChatDraft`), Smart Scroll (`Follow-ChatGPT-DesktopGeneration.ps1`, `Get-ForegroundChat`) and the HUD focus buttons (`focus_chatgpt_for_forced_delivery`).
- OBSERVED: the **unpin change** (committed on this branch right after this log; originally delivered to the operator as `unpin-chatgpt-any-foreground-app.patch`, 5 files: `hud.py`, `Send-Foreground-TextResult.ps1`, `Follow-ChatGPT-DesktopGeneration.ps1`, `tests/test_foreground_egress.py`, `tests/test_native_smart_scroll.py`) replaces the ChatGPT-only process gate with `Test-ChatAppProcessName` (any app except shells, terminals and Notepad-class editors) and makes the HUD focus buttons return to the window the operator was in. Unchanged: originating action visible in the same conversation, exact own draft, one unique Send control.
- OBSERVED tests (Linux, static and Python only): 667 tests, 3 failures + 10 errors both at `5de2bdc` and with the patch; no failing test name appears that was absent from the baseline. Two tests that pinned the old ChatGPT-only gate were updated.
- NOT DONE: no PowerShell/UIA code was run; no Windows qualification; nothing deployed. The change is on the branch but is **not qualified** — do not deploy it before Windows qualification.
- Superseded: `fix-hud-truncation.patch` (written against `8696529`) is not needed at `5de2bdc`.

## Not changed by the unpin change

- Explicit ChatGPT output selection keeps its special handling; other selected apps use window/field identity matching, which may not survive an app that recreates its window.
- File, launcher and HUD-mode names still say ChatGPT (for example `native-chatgpt-app`).

## Open items

1. Confirm which build is running on the PC.
2. Claude Code: pull the branch, re-run the suite (expect the same 3 failures + 10 errors as baseline).
3. Windows qualification of the PowerShell changes before any deployment.
4. Decide whether to switch the HUD output to AUTO.
5. Decide whether to add an operator-chosen app allowlist.
