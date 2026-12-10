# Incident — battery-triggered power transition and recurring manual Courier submission

**Date:** 2026-12-09 PST (2026-12-10 UTC for evening diagnostic receipts)  
**State:** Power transition explained provisionally; charging interruption and automatic submission defect open.  
**Scope:** Canonical Windows Relay installation; documentation only.

## Verified recovery baseline

- Local stable checkpoint: `e6cdc5f03834cdd20c2121dd643a8426a6d22aa1`, recorded by `COURIER-CHECKPOINT-STABLE-20261209-001`. HEAD and index unchanged; extended deduplication absent. Checkpoint is local, not verified on GitHub.
- HUD status fix: [cd3987d](https://github.com/monag144/GPT-Windows-Relay/commit/cd3987dd402bb0bc562b46ec7763018b6c0cf706). All 23 existing button and checkbox definitions retained. Live canary `COURIER-HUD-LIVE-TEST-003`: OK, 22 ms execution, result received.
- Earlier eight reader regression tests passed locally. GitHub source inspection does not constitute Windows GUI qualification.
- After the apparent power interruption the canonical runner was alive and armed, PID 8468, source SHA-256 `3ce58992fa949a073ba9583a458a916153e2c54db9b5016a8e6bbca56117eb62`. Both Auto Read and Auto Send were OFF. No saved result existed for `COURIER-POWER-LOSS-DIAG-20261209-001`. Disabled persisted controls explain this missed automatic operation; operator enabled them and a new action executed. No startup repair established as necessary.

## Power event evidence (PST)

| Time on Dec 9 | Provider / event | Observation |
|---|---|---|
| 13:30:41 | Kernel-Power 524 | Critical Battery Trigger Met |
| 13:30:41 | Kernel-Power 566 | Session transition 28 to 29, PolicyChange, BootId 41 |
| 13:30:43 | Kernel-Power 42 | Entering sleep, reason Battery |
| 13:30:44 | Kernel-Power 107 | Resume from sleep recorded |
| 16:34:56 | Kernel-Power 566 | SxTransition and Unknown session transitions, BootId 41 |
| 16:34:56 | Kernel-Boot 18 | One boot option |
| 17:49 | Win32_Battery | BatteryStatus 2, charge 98% |

The reported last full boot was Dec 2 at 18:35:22 (local date format DD/MM/YYYY). No Kernel-Power 41 was returned by the initial diagnostic; this is not proof that no crash or AC interruption occurred. BootId 41 in event 566 is not event ID 41.

`COURIER-BATTERY-DIAG-004` confirmed Ultimate Performance scheme `4f7fe22f-7e58-475d-bbfb-b0689713d7c4`. Critical battery action index 2 (Hibernate) on AC and DC; critical notification ON; low battery threshold 10% on AC and DC. Critical threshold and capacity values were truncated from the compact receipt. Battery report saved to the local TEMP directory as `courier-battery-report.html`; contents not yet read. Last wake source count zero.

**Interpretation:** critical-battery policy triggered a power transition, consistent with hibernation; an upstream electrical outage, charger disconnection/failure, or battery/gauge fault has not been distinguished. Exact sleep/hibernate transition path remains to be verified. No power settings changed.

## Courier automatic egress incident

| Action | Execution | Submission evidence |
|---|---|---|
| COURIER-POWER-LOSS-DIAG-20261209-002 | COMMAND_FAILED, exit 1, 833 ms, 887 stdout chars | Operator reports manual Send required; data query nevertheless returned usable records. Final unmatched event query is a possible exit-code cause, not proven. |
| COURIER-POWER-FOLLOWUP-003 | OK, 444 ms, 1714 stdout chars | Receipt received; automatic versus manual submission not explicitly established. Runtime status sampled during execution: last read scan 995 ms, stale SUBMIT_ONLY_UNCONFIRMED, stage FOREGROUND_TEXT_FIELD_FOUND, no runner error. |
| COURIER-BATTERY-DIAG-004 | OK, 838 ms, 3486 stdout chars, compact stdout truncated | Operator reports manual Send required. |

Received exact native receipt markers: 002 `NATIVE-RECEIPT-624ca7e82a0e42e7ba674609c23b7797`; 003 `NATIVE-RECEIPT-1f31add74518475298800d9b5af16ace`; 004 `NATIVE-RECEIPT-c1b5ed977d8e4f11a6a092db29b95846`. A received receipt proves arrival in the conversation, not that the automatic sender submitted it or that the local journal marked it SUBMITTED.

The failure is downstream of execution and at least some result insertion. Exact local sender stage and durable outbound phases for each affected ID must be inspected before assigning a root cause. The pre-existing global latch may refer to a different receipt. Payload size is a hypothesis, not a demonstrated causal threshold.

## Performance findings and next work

Published source audit (not a complete local sender audit): repeated PowerShell startup; full UI Automation tree traversal; blocking sender verification in the main loop; 500 ms main loop, 1 s foreground delivery polling, 5 s saved-draft retry interval; Unicode keystroke insertion overhead for larger results. One measured scan took 995 ms; command execution timings exclude transport latency.

1. Inspect exact per-ID outbound journal phases, sender diagnostics and local staged sender source, without editing state.
2. Parse battery history around 13:30 and 16:35; inspect AC/DC transitions, battery capacities and critical threshold.
3. Qualify automatic submission with small and larger controlled payloads; measure detection, insertion and submission separately.
4. Preserve the working checkpoint and all HUD controls. Never replay uncertain submissions or commands, clear journals blindly, or alter verification thresholds merely to make the HUD look healthy. Extended deduplication remains pending local verification.
5. No GitHub Actions; Windows GUI tests require actual local receipts. This incident commit is documentation-only and does not change or deploy runtime code.
