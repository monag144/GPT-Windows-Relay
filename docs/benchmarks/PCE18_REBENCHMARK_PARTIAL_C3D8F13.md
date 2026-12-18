# PCE18 native relay rebenchmark — partial measurements

Candidate: `c3d8f13fe35c8a37b32811d8a4b0b0d5c856351b`. Director checkpoint: `1396f922118e0cb12c44396c5dcbf9bbae09e071`, remote verified unchanged. Windows 11 Home 10.0.22631 x64; Python 3.13.12; 16 logical processors. Native runner source SHA-256 `d26e826b48805d567bf9d4ab429a93a6ee945c2b1449e5f7cdae8f5b3d742889`; scroll worker SHA-256 `955d7f2b3c6a18bb4afc967e5580d7225ae73c72d8bf0258618f3435e4bb4`.

## Qualification and live status

- Focused tests: 96 passed; full regression suite: 685 passed. Three PowerShell sender/scroll scripts parsed with zero errors.
- Runner and canonical HUD restarted; lock confirmed. Runner armed, Auto Read/Send and Smart Scroll on. Scroll worker ran at 1200 ms.
- Worker telemetry updated: owner PID 23276, worker PID 8840, pass count advanced from 6 to 64, `tail_mode=TRANSCRIPT_READ`, one tail candidate, 4093 tail characters, action `IDLE`. This is not proof of viewport movement.
- Director reported a native ChatGPT prolonged-generation trial: after deliberately scrolling up, the viewport did not return to the bottom and did not scroll down. This is a witnessed live failure; the exact in-generation worker state was not captured. A later snapshot showed `IDLE`, zero generation/bottom controls and `TRANSCRIPT_READ`, so it cannot establish the failure mechanism. No live Smart Scroll acceptance is claimed.
- Controlled synthetic formatter experiment: stdout `CANARY  \t\r\n` becomes `CANARY` after reminder insertion/removal (`EXACT=False`). This confirms component-level trailing-whitespace loss; actual GPT-received payload was not tested in this run.

## Protocol gates

| Gate | Result | Evidence |
|---|---|---|
| N01 | UNPROVEN | 0/100 exchanges run; no dedicated benchmark conversation available. |
| N02 | UNPROVEN | No per-action timings; median, p95, maximum, mean and throughput unavailable. |
| N03 | UNPROVEN | No independent side-effect witness, replay or collision trials run. |
| N04 | UNPROVEN | No controlled conversation/app continuity trials run. |
| N05 | UNPROVEN | Fault trials not run; protocol places them after endurance. |
| N06 | FAIL | Director witnessed one native generation trial fail to return to bottom after scrolling up. Remaining four trials, stop/resume, idle and HUD click/persistence checks unproven. |
| N07 | FAIL (component); live UNPROVEN | Synthetic formatter strips trailing whitespace as described above; 0/100 received payload comparisons. |
| N08 | UNPROVEN | Partial background sample below; no endurance or same-workload baseline. |

## Partial resource sample and failed instrumentation

One nominal 300-iteration sample ran for 324.37 seconds, with 299 retained observations. The command-line-matched runner, HUD, scroll, scanner and sender processes yielded provisional summed working-set mean 237.49 MiB, p95 296.29 MiB, peak 306.19 MiB; private-memory mean 185.64 MiB, peak 247.46 MiB. Transient children may be missed between observations. Workload was not independently verified idle for every sample. No raw trace was retained, so these are exploratory, not benchmark-grade results.

CPU summary was all zero despite nonzero cumulative process CPU and is invalid. The process-count aggregation accidentally reported the number of observations, not the number of processes; process-count summary is invalid. Private-memory p95 and cycle-frequency measurements were not captured. A subsequent point-in-time snapshot found six matching processes, including a transient PowerShell process; that is not a distribution. Repeat instrumentation with per-process CPU time deltas divided by actual intervals, explicit sample records and process counts, raw traces, and correct child-process attribution.

The October browser-era gradebook and the protocol's historical execution durations are not comparable to native end-to-end endurance. The approved checkpoint was not deployed under the same workload; baseline and performance deltas are unmeasured. No 100/100, latency or reliability claim is made.
