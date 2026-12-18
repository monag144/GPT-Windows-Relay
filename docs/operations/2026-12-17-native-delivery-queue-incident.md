# Native delivery queue incident — December 17, 2026 Pacific

Status: backlog mechanism identified. Original per-click outcomes unresolved.
Evidence: operator queue snapshot at 2026-12-18 02:12:19 UTC (Dec 17, 18:12:19 PST), prior [execution log](2026-12-16-paycom-relay-execution-log.txt), conversation receipt and code review at fbd808a49db62df1f54f4ffd6d676c410f55ff5c. The export does not identify the binary revision for each event.

All five archived records show one counted attempt, CLICK_COMPLETED, SENDER_NO_RECEIPT and SUBMIT_UNCERTAIN. No holds or send-only attempts are recorded. These are unresolved delivery records. There is no evidence of a blocked FIFO or five failed commands.

| Action | Submission start UTC | Sender finished UTC | Sender interval |
|---|---|---|---:|
| PAYCOM-20261216-007 | Dec 17 06:25:08 | 06:25:39 | 31 s |
| PAYCOM-20261216-008 | Dec 17 06:26:54 | 06:27:48 | 54 s |
| PAYCOM-20261216-016 | Dec 17 06:33:02 | 06:33:31 | 29 s |
| PAYCOM-20261216-018 | Dec 17 06:34:44 | 06:35:20 | 36 s |
| PCE18-NATIVE-SCROLL-DIAG-007 | Dec 18 01:32:24 | 01:32:39 | 15 s |

Intervals include sender preparation and verification. They do not measure GPT receipt latency. Four records persisted for over 19 hours. The fifth initially reported NO_WRITABLE_EDITOR, then progressed to CLICK_COMPLETED. All five have documented successful execution. The operator reported manual delivery of the fifth and its result appeared in conversation. Its journal remained uncertain at export. Two older entries (008, 018) had garbled output in the historical log. That warrants integrity testing but cannot explain the entire set.

## Why records accumulate

- windows-relay/tools/Send-Foreground-TextResult.ps1 lines 1544–1565 checks up to 50 times with 200 ms sleeps plus accessibility work. Confirmation requires the editor marker to disappear, the transcript marker to be detectable and no uniquely eligible Send button to be found. Exceptions are silently caught. The journal cannot distinguish a retained draft, delayed transcript rendering, a missed accessibility read or another Send control.
- windows-relay/desktop_native_relay.py defaults to SUBMIT_UNCERTAIN and SENDER_NO_RECEIPT. The ordinary scheduler selects READY/PRE_SUBMIT_FAILED or SEND_PENDING. Automatic replay of an uncertain click could duplicate delivery. Explicit receipt reconciliation and operator Force Send are separate paths. Later manual delivery by itself did not update the fifth record.
- The export is a pre-clear snapshot and cannot certify the subsequent clear. No action was replayed during this review.

## Corrective work and acceptance

Record post-click observations separately (draft present/absent/unreadable, transcript match, Send control count, exception category and elapsed time). Recheck uncertain deliveries read-only and reconcile a verified posted receipt outside the composer against the original ID and nonce. Keep unresolved cases visible. Test delayed rendering, stale controls, manual sends, retained drafts and restarts. Require zero additional executions and zero duplicate posts. Keep raw exports, local paths, payloads and receipt tokens private.
