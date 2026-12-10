# Courier sender exact-draft hotfix — 2026-12-09 PST

Detection hotfix df99113: 5/5 Windows tests passed; singleton runner/HUD restored. LIVE-001 received (23 chars, 23 ms execution) but journal SUBMIT_ONLY_DRAFT_CLEARED_UNCONFIRMED. LIVE-002 (1380 chars, 22 ms) and SENDER-FORENSICS-001 (40 ms) required manual Send; LIVE-002 journal SUBMIT_ONLY_DRAFT_NOT_EXACT. Scanner 1049 ms. Timings are not end-to-end.

Reconstructed operator sender/state blobs d253fd1697047f09e4ac8566ae7c01f310c52fd6 and b069f63db7dc2ec24b2a5802af559530c5c51e8d from the supplied diff. Base deff2364548cea56a01d580e214a835aa18d577e is a patch base, not a complete local checkpoint.

Source defects: initial polling terminated at marker/Send visibility before full-frame proof; exact validation chose the longest UIA text read; recovery ended confirmation at first composer clearance before transcript hydration; recovered click lacked script-scope submission latch.

Changes: full lexical comparison preserves quoted JSON strings and token boundaries, ignores inter-token formatting only. Independently inspect both focused editor patterns; conflicting evidence blocks Send. Flatten chat transport CR/LF, retaining saved wire. Poll exact proof, leave incomplete drafts pending without retyping. Recheck exact draft before a single explicit Send click. Keep read-only confirmation polling after clearance; latch recovered click before mouse-down and never classify a post-click exception as a deferral. No Enter fallback, journal clearing, replay, HUD changes or new execution path.

Five new qualification tests (one requires PowerShell), Windows/live GUI verification pending. Size-sensitive UIA lag is a hypothesis, not a measured cause. Apply ONLY the delta from deff2364 to its hotfix child. Stable checkpoint e6cdc5f unchanged; no GitHub Actions. Existing uncertain receipts remain untouched.
