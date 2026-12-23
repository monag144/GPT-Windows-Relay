# PCE18 live restart and qualification log

**Date:** 2026-12-23 (America/Los_Angeles)
**Branch:** `fix/pce18-native-send-smart-scroll-20261215`
**Live code:** runner pid 9108, `runner_source_sha256` `09c0feb7b08f621900011ec18e7cea940ad9acf4ff3926d86683e30d73300285`, which matches the checked-out `windows-relay/desktop_native_relay.py` (observed).
**Commits on the branch:** `20d57b0`, `723ee4c`, `e11ec90`, `6dca31b`, `f131fb2` (pushed).

## Tests (observed, Windows)

- Full suite at `f131fb2`: 720 tests, all passing (run as four parallel parts; totals match).
- PowerShell parser: all 17 `.ps1` files in `windows-relay\tools` parse with 0 errors.
- Last qualified run before this series, `8b26e5d`: 77 focused / 681 full / 3 parser checks. Not directly comparable.

## Changes in this pass

- GO and HUD accept the renamed phases (`e11ec90`).
- The scanner reports the handle of the window it read; a window switch marks on-screen packets as context, so they do not run (`6dca31b`).
- The scanner's excluded process list now matches the sender's: OpenConsole, PowerShell ISE, mintty, bash, WSL, Notepad, Notepad++ and WordPad are excluded too. A test keeps the two lists equal (`f131fb2`).

## Restart (observed)

- Stopped the stale runner, its launcher, the smart-scroll reader and the HUD process it owned. The old runner (pid 30968) had already exited when its launcher was stopped.
- Started with `windows-relay\START-CHATGPT-DESKTOP-NATIVE.cmd` from the main folder.
- Runner status after start: `IDLE`, not `WAITING_FOR_FOREGROUND_APP` or `FORWARDING_NO_FOREGROUND_APP`. `IDLE` is the new code's normal state when a foreground app is readable. The brief's expected names are the waiting states, which apply when no app is readable. This is a difference from the brief, not a failure.

## Live checks a-g

| Check | Status |
| --- | --- |
| a. Packet in the window already in front runs once and the result is delivered | Not run. Needs the operator to show a fresh packet in Claude. |
| b. Packet appears while another window is in front, then the operator switches to it; must not run | Not run. Needs the operator. Log line `NATIVE_FOREGROUND_CHANGED_BASELINE=` is the expected evidence. Covered by unit tests only. |
| c. Packet in a terminal is not read | Not run live. The exclusion list is covered by a test (see g). |
| d. Packet in Notepad never gets Enter or Send | Not run live. The sender exclusion is covered by existing tests. |
| e. Restart with an old packet still on screen does not replay it | Not run live. Covered by the baseline at startup, which is tested. |
| f. Composer holding an unrelated draft: result held, not sent over it | Not run live. Existing behaviour, not changed in this pass. |
| g. Scanner uses the same process list as the sender | Done in code (`f131fb2`), verified by `test_scanner_and_sender_exclude_the_same_process_names`. |

## Not done

- Live checks a-f: these need someone at the screen with fresh canary packets. Nothing was typed into any app.
- Finding 3 is resolved by g.
