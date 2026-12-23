# Document names and authority audit — 2026-12-22

**Written:** 2026-12-22 20:35 PST (2026-12-23T0435Z), branch `fix/pce18-native-send-smart-scroll-20261215` at `b030613`. Method: file list and first lines read today. Nothing was renamed in this pass. Renames break links, so they are proposals for the Director to approve. Earlier audit for context: `WINDOWS_RELAY_DOCUMENT_AUTHORITY_AUDIT_2026-10-09.md`.

**Rule applied:** every document carries a relevant name and a date. Time is the source of truth, so the newest dated document wins and an undated file has no authority.

## What exists

- Not found anywhere in the tree: `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, a start-here file, a checklist file.
- Pointer files kept for old tools: `README.md`, `windows-relay/README.md`, `windows-relay/TASKS.md`, `docs/RELAY_OPERATIONAL_RULES.md`, `docs/windows-relay-mission-and-roadmap.md`. The last four are dated inside.
- Git commit dates are not usable here: every file reports 2026-12-22 from a bulk commit. Dates below come from file names and first lines.

## Stale authority (older than the native relay work)

| File | Problem as of 2026-12-22 |
| --- | --- |
| `README.md` (root) | Undated. Names `wip/windows-relay-rebuilt-resynced-2047-101026` as the active branch, but current work is on `fix/pce18-native-send-smart-scroll-20261215`. Describes the Firefox v0.3.18 install as the verified deployment, and ChatGPT as the working engineer. |
| `docs/roadmap/WINDOWS_RELAY_TASK_BACKLOG_2026-10-09.md` | Firefox and ChatGPT-browser era. Superseded for the native path by `WINDOWS_RELAY_NATIVE_TODO_2026-12-22.md`. |
| `docs/roadmap/WINDOWS_RELAY_MISSION_AND_PRIORITIES_2026-10-09.md` | Mission says "ChatGPT to Windows bridge". Current requirement is any foreground app. |
| `windows-relay/README.md`, `windows-relay/TASKS.md` | Dated 2026-10-09 inside, undated in the file name. Same Firefox-era content. |
| `windows-relay/README.txt` | Dated 2026-10-01 inside, browser repair instructions under a generic name. |
| `docs/index/WINDOWS_RELAY_DOCUMENTATION_INDEX_2026-10-09.md` | Does not list anything after 2026-10-12. |

## Undated names (no date in the file name)

`docs/RELAY_OPERATIONAL_RULES.md`, `docs/windows-relay-mission-and-roadmap.md`, `docs/relay-sandwich-procedure.md`, `docs/windows-relay-established-facts.md`, `docs/job-application-engine-v2.md`, `docs/guides/COMMAND_COURIER_TEXT_FORWARDING.md`, `docs/benchmarks/PCE18_REBENCHMARK_PARTIAL_C3D8F13.md`, `windows-relay/README.md`, `windows-relay/README.txt`, `windows-relay/TASKS.md`, root `README.md`.

## Names that no longer say what the thing does

| Name | Why |
| --- | --- |
| `windows-relay/tools/Watch-ChatGPT-ActionCandidates.ps1` | Now reads the foreground window of any app. |
| `windows-relay/tools/Follow-ChatGPT-DesktopGeneration.ps1` | Smart Scroll for any foreground app. |
| `windows-relay/START-CHATGPT-DESKTOP-NATIVE.cmd` | The launcher CC used on 2026-12-22. Not ChatGPT-only. |
| `windows-relay/START-CHATGPT-DESKTOP-RELAY.cmd`, `START-GPT-WINDOWS-RELAY.bat`, `START-RELAY.bat`, `RESTART-RELAY.bat`, `START-HUD.bat` | Five more launchers with no indication of which is current. unknown which are still used. |
| Test names containing `ChatGPT`, `Test-ChatGPTSubmissionTarget`, runner phase `native-chatgpt-app` | Names kept for compatibility. |

## Proposed actions (not done)

1. Add a dated one-line banner to the stale files above pointing to the newest dated file. Done in this pass only for the 2026-10-09 backlog and `windows-relay/TASKS.md`.
2. Rewrite the root `README.md` as a short dated pointer: current branch, current to-do, current qualification log.
3. Rename undated files to `<SUBJECT>_<date>.md` and leave a one-line pointer at the old path for old tools.
4. Rename the ChatGPT-labeled scripts and launchers in one change, with tests and the HUD launch paths updated together. Do not do this while CC is qualifying.
5. Pick one launcher, mark it current, and mark the rest retired by date.
6. Create the missing agent entry file (`AGENTS_2026-12-22.md` or similar) with the current mission, the branch, and the pointer to the newest to-do. Name to be chosen by the Director.
