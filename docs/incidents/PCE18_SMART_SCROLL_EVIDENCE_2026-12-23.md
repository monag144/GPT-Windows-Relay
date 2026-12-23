# PCE18 Smart Scroll and auto-detect evidence log

**Date:** 2026-12-23 (America/Los_Angeles)
**Branch:** `fix/pce18-native-send-smart-scroll-20261215`
**Scope:** evidence only. No code changed. No packets shown in any app. No restart.

## Observed

- The runner (`desktop_native_relay.py`) logs only with `print` to its console (`note()`). It writes no log file, so a run that is not captured in a console is lost.
- Live runner at check time: `IDLE`, the code at commit `f131fb2` (see the earlier restart log).
- Read-only UIA scan of the foreground window while this check ran: the foreground process was the Claude desktop app. 372 accessible nodes. Control types present: 75 buttons, 2 documents, 1 edit, 112 text, 9 lists, 31 status bar nodes. A `ControlType.Document` control exists in this window.
- Buttons matching `stop`, `scroll`, `bottom` or `latest` in that window: one `Stop` button (AutomationId `_r_no1_`), which belongs to a task-stop control, not to a chat reply. No "Stop generating" or "Scroll to bottom" button was present. Nothing was streaming, so a generation-stop control would not be expected.
- `smart-scroll-status.json` on disk is dated 2026-12-22 21:07, so it predates this check. It does not show live behaviour.
- The foreground window here was not a claude.ai chat with a streaming reply, so this scan does not test Smart Scroll.

## Not done

- Runner restart with console output saved to a file: not done, because it would interrupt the live armed runner. Needs confirmation.
- Canary checks 2 and 3 (packet in Claude; packet after the HUD click, with `NATIVE_FOREGROUND_CHANGED_BASELINE=`): need a person to show the packets in the app.
- Smart Scroll diagnostics over a long streaming reply: not run. The diagnostic acts on the foreground window, so it needs a person to start it with a real streaming reply.

## Inference (not confirmed)

- The HUD click followed by returning to Claude would look like a window switch and would baseline packets already on screen. This matches the report, but has not been reproduced.
- Smart Scroll may find nothing to follow in the Claude chat window if it does not expose a stop or bottom control. The scan above is consistent with that, but it did not test a streaming reply.

## Canary B result (2026-12-23, after the baseline fix in 2081561)

- Packet `PCE18-CANARY-B-20261222-2116` (`echo PCE18_CANARY_B_OK`) was shown in the Claude app with Claude in front.
- Observed in the runner log: `NATIVE_ACTION_EXECUTE` once, `NATIVE_ACTION_RESULT ... STATUS=OK`, and `NATIVE_DELIVERY_PHASE=SUBMITTED`, with the sender stages `TEXT_INSERTION_VERIFIED`, `CLICK_COMPLETED` and `CONFIRMED_IN_CONVERSATION`.
- Observed: the result file `results\PCE18-CANARY-B-20261222-2116.json` exists, with exit code 0 and stdout `PCE18_CANARY_B_OK`.
- Canary A (`PCE18-CANARY-A-20261222-2115`) did not run before the fix. Its ID may have been marked as baseline at startup. Not re-tested.
- Not tested in this pass: the HUD-click window switch (check b), terminal, Notepad, restart replay, and the unrelated-draft hold (checks c–f).
