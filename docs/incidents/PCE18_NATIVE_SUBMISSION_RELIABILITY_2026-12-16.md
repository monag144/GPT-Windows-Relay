# PCE18 — Native result submission reliability and recovery incident
**Date:** 2026-12-16 (America/Los_Angeles; original screenshot also dated 2026-12-15)
**Scope:** GPT Windows Relay native ChatGPT desktop sender, delivery queue, HUD and Smart Scroll.
**Baseline checkpoint:** `9adb2619def6e97ac4b5438e276e02cad8332bf2` (unchanged).
**Last locally qualified deployment before this repair:** `8b26e5d741ac81b223041f0d5b1e087e1a1aa2f2` — 77 focused / 681 full-suite passing, three PowerShell parser checks. This is not live acceptance.

## Evidence and chronology

- 2026-12-15, approximately 23:12 local: Scheduler & Timekeeper showed a populated PAYCOM-20261215-003 result composer and a green enabled Send button. The HUD reported Send pending but displayed PAYCOM-20261215-002 as LAST. A visible populated composer did not establish successful submission.
- 2026-12-16: the fresh short acceptance command PCE18-LIVE-ACCEPTANCE-002 produced an actual received relay frame, 25 stdout characters, exit code 0. The result alone does not prove the operator never manually clicked.
- 2026-12-16, approximately 17:37 local: the Scheduler conversation again showed a populated result composer (PAYCOM-20261216-004), enabled green Send, and the HUD in DELIVERING/SEND_PENDING. The prior ASCII-space transport workaround visibly inflated the text with literal Unicode escape sequences.
- The journal showed PAYCOM-004 in SEND_PENDING, attempt_count=1, submit_only_attempt_count=0, saved result intact, and the latest sender stage SELECTED_CHATGPT_NOT_FOREGROUND. A later terminal inspection may itself have changed focus; this stage cannot establish the initial failure.
- Subsequent deployments recorded SELECTED_CHATGPT_NOT_FOREGROUND, EDITOR_FOCUS_NOT_VERIFIED and SUBMIT_ONLY_NO_OWN_DRAFT. The read-only inspector found one focused composer with length 1 from all providers and disabled Send; it did not establish that the original Scheduler conversation was selected. The stored frame was 3,530 characters. No evidence of automatic Send activation was reported for PAYCOM-004; no command replay was authorized.

Screenshots contain private desktop/browser information; do not commit or reproduce the raw images or browser contents in the public repository.

## Confirmed implementation defects

1. The earlier output selector persisted transient HWND/process/runtime IDs. ChatGPT can recreate its editor; these IDs are not conversation identity.
2. The initial sender required repeated whole-frame UIA readback even after all input events were accepted and the app exposed enabled Send. Provider disagreement and failed marker searches could block the exact same unsent draft indefinitely.
3. The selected app was not the originating conversation. Empty composer findings in a different chat were misinterpreted as evidence about a pending result.
4. SEND_PENDING recovery had no route to restore a disappeared draft from its durable result even when no Send activation had happened.
5. Encoding all literal spaces and non-ASCII characters as JSON escapes expanded normal text unnecessarily.
6. Recovery and initial delivery were synchronous subprocess calls (up to 70 seconds) in the scanner loop. The first pending result was repeatedly selected, so stale conversations could starve newer work.
7. Runtime display conflated execution ID with delivery ID. The sender's most recent error also overwrote earlier evidence; some UIA exceptions were swallowed.
8. Operator delivery-control CLI paths opened a second writable journal while the native singleton was active; State startup recovery could misclassify in-flight work. Queue those mutations through the singleton instead.

The original initial PAYCOM-004 rejection is not proven: the original diagnostic was overwritten, and later screenshots/probes were not synchronized with that attempt. These are code-confirmed design defects and observed failure modes, not a claim of forensic certainty.

## Repair decisions

- Fresh native ChatGPT delivery: recognize the originating action frame in the active conversation, start with an empty composer, issue the saved result's complete keyboard input, observe the Send transition, then activate the explicit native Send control once. Full accessibility readback is not a precondition for fresh owned input. Preserve the existing ambiguous-post no-replay rule.
- Existing draft: keep receipt-bound ownership checks; use independent chunked UIA reads. An empty composer may return SEND_PENDING to READY only when the original action is visible and no receipt is observed. Restore the saved outbox, never rerun EXEC. If a receipt is observed without reliable confirmation, hold as uncertain rather than send again.
- Preserve original JSON spaces and Unicode. Flatten only physical newlines; retain canonical normalization for comparisons, not for transport.
- Use a single in-process delivery thread with shared journal locking, alternating initial/recovery work and rotating candidates. Scanner can continue read-only detection; do not permit simultaneous sender processes. Queue operator journal mutations until sender idle; retain STOP/OFF and singleton semantics.
- Show actual delivery ID separately from execution ID; do not label SEND_PENDING as a verified draft. Keep bounded stage history and payload-free exception metadata. Smart Scroll must not compete during an active delivery transaction.

## Acceptance criteria (not yet verified)

- Pull and qualify exact repair tip; full suite, focused behavioral tests and PowerShell syntax checks. Restart native runner and canonical HUD only if qualified.
- While the original Scheduler conversation is foreground, inspect the existing pending PAYCOM-004 draft or recover its saved result once. Do not replay its command. Do not send private data into the engineering conversation.
- Fresh harmless short, 4 KB, 16 KB and 32 KB results: compare actual received payload against the saved result, including Unicode, repeated spaces, tabs/newlines and JSON escapes. Observe automatic Send with no manual intervention.
- Navigate away/back, leave an unrelated draft, test a missing owned draft, and test background Invoke when available. No wrong-conversation post, no unrelated draft overwrite, no duplicate command or post. An uncertain activation must not retry.
- Confirm scanner can accept a fresh harmless command while a recovery probe is blocked, and newer eligible results are not starved. Verify HUD delivery ID against the composer/result and confirm Smart Scroll during prolonged generation.
- Report actual live evidence and exact failures. Passing tests or a running worker alone does not certify operational reliability.

## Known limitations

Desktop UIA is not a stable conversation API. Source matching uses the visible action frame rather than a durable native conversation ID; navigation or virtualized history may prevent matching. A successful input-event count is not proof that the app retained every character; live received-payload comparison is essential. Recovery of an old draft without readable ownership or source evidence remains pending rather than sending to an arbitrary chat. No Windows runtime is available to the source author in this session; Codex must perform qualification and deployment.
