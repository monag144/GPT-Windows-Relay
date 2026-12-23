# PCE18 foreground-app unpin: Windows qualification result

**Date:** 2026-12-22 (America/Los_Angeles)
**Branch / commit tested:** `fix/pce18-native-send-smart-scroll-20261215` @ `20d57b0`, fast-forwarded from `eec7aaa`
**Verdict:** Still NOT QUALIFIED for deployment. The three new test failures are fixed (see Fix below), and the full suite passes on Windows. Finding 2 is open. The runner and HUD were not restarted, and no canary was run.

## Fix (second commit)

- `command_courier.py` (`go`), `hud.py` (status text and GO readiness) now accept the renamed phases `WAITING_FOR_FOREGROUND_APP` and `FORWARDING_NO_FOREGROUND_APP`. The old names are still accepted, for a runner started before the rename.
- The three tests were updated to the new names. The GO test now runs all four phase names, not just a text match.
- Full suite on Windows after the fix: 711 tests, all passing (run as four parallel parts; totals match).

Findings 1 and 3 are addressed by this fix only for the phase names. Finding 3 (the scanner's block list and its text-box reads) is not changed.

## Tests (Windows, from `windows-relay`)

| Run | Result |
| --- | --- |
| Full suite at `20d57b0` | 711 tests, 3 failures, 0 errors, 0 skipped |
| Full suite at `eec7aaa` (exported copy, same PC) | 709 tests, all passing |
| Sender, Smart Scroll, HUD, protocol selection at `20d57b0` | 154 tests, 1 failure (the first one below) |
| PowerShell parser, every `.ps1` in `windows-relay/tools` | 17 files, 0 parse errors |

Last recorded qualified run, for reference: `8b26e5d`, 77 focused / 681 full / 3 parser checks. The 154-test selection is broader than that 77-test one, so those two counts are not comparable.

### New failures

None of these names is in `PCE18_CHECKPOINT_TEST_FAILURES_2026-12-15.md`, and all three pass at `eec7aaa`.

- `test_command_courier_hud_settings.CourierHudStartupTests.test_delayed_app_at_login_does_not_form_empty_execution_baseline`: expects `NATIVE_CHATGPT_APP_NOT_READY`; actual `NATIVE_FOREGROUND_APP_NOT_READY`.
- `test_courier_detection_hotfix.CourierDetectionHotfixTests.test_failed_document_read_is_not_accepted_as_baseline`: same mismatch.
- `test_courier_forwarder.TextForwarderTests.test_native_runner_routes_before_chatgpt_scanner`: expects the `FORWARDING_NO_CHATGPT` literal, which is now `FORWARDING_NO_FOREGROUND_APP`.

All 14 failures listed in the 2026-12-15 checkpoint now pass on Windows, including the HUD ones.

## Findings

1. **The rename is incomplete, and it breaks GO.** `desktop_native_relay.py` now emits `WAITING_FOR_FOREGROUND_APP` and `FORWARDING_NO_FOREGROUND_APP`. `command_courier.py` (`go`) and `hud.py` (status text and GO readiness) only know the old names. Reproduced with mocked state: `go()` returns 0 for both old names and raises `COURIER_GO_UNVERIFIED_RUNTIME_PHASE` for both new names. A foreground shell or terminal leads to these phases, because the scanner ignores those windows. By code reading, the HUD would also lose its waiting text and not treat these phases as ready.
2. **Old packets that never ran can execute on first sight (code reading, not run live).** The baseline covers only the app in front when it is taken. Later packets are skipped only if already seen or already in the journal, and there is no age check. With Auto Read on and the relay armed, bringing another app or conversation with an old, never-run packet to the front would execute it. Scanning any app makes this more likely than before.
3. **The scanner and sender exclude different apps.** The sender and Smart Scroll exclude `powershell_ise`, `openconsole`, `mintty`, `bash`, `wsl`, `wslhost`, Notepad, Notepad++ and WordPad. The scanner excludes only `cmd`, `conhost`, `powershell`, `pwsh`, `WindowsTerminal` and `wt`, so it can read packets in the others. It also reads editable fields now, so an unsent draft can count as a packet.
4. **The pull partly updated the live relay.** The runner and HUD processes started at 16:42 and still run the older Python code, but the runner starts the scanner and sender `.ps1` files from this checkout each time it uses them. It is therefore running old Python with new PowerShell. Status after the pull was `IDLE` with no runner error, and the last action was unchanged.

## Live checks

- One read-only scanner pass, with packets not emitted: exit 0, foreground app found (ChatGPT), 18 text reads, 0 packets.
- Output setting (`output-target.json`): mode `selected`, app `ChatGPT`, last written 2026-12-15. Not changed.

## Decision and change: packets visible when the operator switches window

Operator decision (2026-12-22): packets already visible when the operator moves to a window are context, not instructions. Implemented:

- The scanner reports the handle of the window it read (`FOREGROUND_WINDOW_HANDLE=`).
- The runner marks every packet on screen as seen when the foreground window changes (`foreground_change_rebaselines`). They are never executed on that switch. Logged as `NATIVE_FOREGROUND_CHANGED_BASELINE=`.
- A new packet that appears later in the same window still runs.

Limits: a new conversation inside the same window keeps the same handle, so its packets are not re-baselined. A packet that arrives while the operator is in another app is not seen until that window is foreground, and then it is marked as context and does not run.
Tests: `tests/test_foreground_switch_baseline.py`. Full suite on Windows: 719 tests, all passing.
Four older tests that pinned the old scan-call text were updated to the new call.

## Not done

- Finding 3 (scanner block list differs from sender list): no change made.

- Canaries: exactly-once run and same-chat result in a non-ChatGPT app; terminal packet ignored; no re-execution after restart. They need the new runner, which was not started because of the new failures.
- Restart of the native runner and HUD.

## Next

1. Align the scanner's block list with the sender's (finding 3).
2. Restart and canaries, then update this report.
