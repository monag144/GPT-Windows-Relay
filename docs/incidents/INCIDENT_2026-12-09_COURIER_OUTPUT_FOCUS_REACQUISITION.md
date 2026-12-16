# Same-window output focus reacquisition

Operator canary COURIER-OUTPUT-FOCUS-TEST-001 executed and remained queued; screenshot shows AUTO, Auto Read/Send on, waiting for text field. Exact live provider failure not established. The preceding build required selected destinations to remain focused; that contradicted intended field selection UX.

Changes: selected mode restores the same still-valid UIA runtime ID or native child HWND only inside the already-foreground window and original process lifetime. No switching apps, no stale field fallback. AUTO can recover a unique native editor via UIA focus when there are no eligible UIA fields; probe failures no longer abort the UIA path. Multiple candidates require explicit selection. Editor click fallback uses a provider clickable point and checks hit ancestry; no blind center click. Capture stays read-only. HUD exposes no-target reasons. No sender submission/journal/dedup changes, no re-execution, no Actions.

Tests: five new source-contract checks and updated existing selection contract. Windows parser and live qualification pending. Apply only delta from 9c3efac. Selected HWND must be foreground; custom controls without verified focus/readback remain unsupported. Existing queued result may deliver after restart when Auto Send is enabled; no fresh command necessary until observed.
