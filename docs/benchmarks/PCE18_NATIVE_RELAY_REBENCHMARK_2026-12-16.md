# PCE18 — Native Windows Relay formal rebenchmark

Date: 2026-12-16 PST. Status: protocol prepared; live results not yet measured.
Repository: monag144/GPT-Windows-Relay.
Director-approved recovery point: 1396f922118e0cb12c44396c5dcbf9bbae09e071.
Prior diagnostic-repair tip: fcae60be9705932e38f52e6a34d18923c9939edb.

## Historical evidence

- October 9 strict gradebook: 11/28 gates met threshold (39.29% evidence sufficiency); 11/16 observed gates met threshold (68.75%). Browser-era architecture. This was not a 100-command success rate. Reference: feature branch pce14/behavioral-relay-benchmarks, commit 3503f40b2a52a4e62963084181b534dd726005ff, benchmarks/REPORT_2026-10-09T2300Z_RELAY_STRICT_PERFORMANCE_GRADES.md.
- December 8–9 canaries: execution durations of 24 ms and 22 ms, reported in historical conversation. These are not end-to-end delivery measurements. Historical screen-recording estimates of submission near 13 s are approximate, not a measured distribution.
- December 16 native scroll sensitivity revision a47461aaab9d3ec36317ce2b27d343928dc70b92: 95 focused, 684 full regression tests, three PowerShell syntax checks. Director witnessed live delivery and at least one downward scroll, rated scrolling 60%, and subsequently reported scrolling no longer works. Do not certify this revision as a live scroll pass.
- Previous diagnostic heartbeat repair fcae60be9705932e38f52e6a34d18923c9939edb was published; current Windows deployment must be established from actual source/runtime identity.

## Required order

1. Qualify and deploy the scroll repair. Inspect the live scroll diagnostic (worker PID, pass counter, tail_mode, tail_candidates, tail_chars, action, generation and bottom controls). Observe actual viewport behavior during native ChatGPT generation; do not infer it from a running process or a probe alone. Confirm idle manual browsing remains unrestricted, scrolling stops when a complete command is printed, next generation rearms it, and the persistent HUD toggle works. Test the native ChatGPT interface, not only the Codex interface.
2. Pin the candidate SHA and deployed source hashes; record Windows/Python versions and runtime identity, relevant configuration, actual idle background process inventory. Do not change the build during a scored run.
3. Run the same native benchmark on the Director-approved checkpoint if operationally practical, then the corrected candidate. Keep the older approved branch intact. If the baseline cannot be safely run, explicitly mark it unmeasured. Do not replace it with the browser-era gradebook.
4. Run fault tests after uninterrupted endurance, not during it. Use a dedicated non-sensitive benchmark conversation and harmless synthetic data. Do not disturb actual payroll or unrelated work. No GitHub Actions required. Preserve the normal relay execution and duplicate-protection path.

## Acceptance matrix

| ID | Test | Required evidence / acceptance |
|---|---|---|
| N01 | Persistent execution | 100 consecutive distinct native action IDs, 100 corresponding actual GPT receipts, in sequence, zero unexpected manual interventions. A single relay command containing a loop of 100 shell executions is not 100 relay commands. A failed attempt or missing result is recorded; do not replace it with a fresh success. |
| N02 | Latency | For each action, record emitted, execution-start, execution-end, saved-result-ready, submitted and GPT-received times when observable. Separate shell duration, dispatch-to-start, result-ready-to-GPT delivery, and complete round-trip. Report count, p50, p95, maximum and mean in ms, plus commands/minute. Note timestamp granularity and observation uncertainty. |
| N03 | Duplicate prevention | Independent append-only side-effect witness keyed by ID; deliberately rediscover identical IDs, replay after restart, and test same-ID/different-payload collision with harmless payloads. Zero second effects and zero unintended duplicate receipts. Journal alone is not proof. |
| N04 | Session continuity | Exercise at least three real conversation changes, a native runner restart, and a ChatGPT app restart in separate controlled trials. Verify original IDs, saved results, correct destination, and fresh commands after restart. Do not replay uncertain prior effects. |
| N05 | Failure recovery | At least three trials per failure class: bounded command timeout, temporary app/connection unavailability, interrupted result delivery before activation, and ambiguous post-activation result. Verify recovery of saved results where appropriate and next fresh command; never replay an uncertain command. Record recovery time and any intervention. |
| N06 | Smart Scroll | At least five prolonged generations in native ChatGPT containing harmless relay commands. Observe a deliberate scroll-up during generation, return to newest text, stop at complete packet, resume in next generation, five idle manual-scroll checks, ON/OFF/ON and restart persistence. Record actual viewport evidence and worker metadata. |
| N07 | Output integrity | Compare all 100 actual received JSON payloads with independent expected payload and native outbox/saved result, including receipt ID, session, nonce, stdout/stderr, Unicode, repeated spaces, CRLF, tabs, escape sequences, exit status. Separate small and larger payloads up to the configured result cap; test deliberate truncation and trailing whitespace explicitly. Expected truncation must be declared, not counted as full output. |
| N08 | Resource efficiency | Measure background relay CPU and RAM at 1 s intervals for 5 min idle and throughout endurance. Include runner, HUD, scroll, transient scanner/sender and child processes attributable to this relay. Report mean/p95 CPU (one-core-equivalent and machine-normalized), working-set mean/p95/peak, private memory where available, process count and scan/scroll cycle frequency. Compare same-machine, same-workload baseline vs candidate. |

### Integrity defect to verify, not conceal

Source inspection at the prior diagnostic tip found that the shared result formatter strips trailing whitespace when adding its browser-era reminder; native outbox construction strips it again when removing that reminder. This is a known potential exact-output mismatch. Do not normalize away the discrepancy or label all output byte-exact. Preserve evidence, distinguish intentional result presentation limits from unintended content loss, and repair separately if the test reproduces it.

### Benchmark evidence format

Use a unique run ID. Use an independently observed local append-only canary side-effect witness; each command appends its ID once and prints deterministic synthetic data. Keep raw traces locally. Record per-action unique ID, session, packet emitted UTC, execution duration, saved result timestamp, observed GPT receipt UTC, payload digest and integrity verdict, repeat effect count, delivery attempts and intervention count. Use synchronized clocks; distinguish host transcript confirmation from actual GPT reception. State whether time is direct measurement or approximation. Do not infer GPT receipt from the saved file or SUBMITTED alone.

Report each gate PASS/FAIL/UNPROVEN, numerators/denominators, test dates, pinned revision, intervention totals, latency distributions, resource results, before/after deltas for comparable metrics, and evidence hashes. For continuity and failure tests, report each scenario independently. Do not average away missing receipts or duplicates. Report actual results even when they miss targets. No performance SLA is fabricated; the initial repeat establishes a comparable measured baseline. Use the historical gradebook's >=90% evidence threshold for continuity of reporting, but the 100/100 receipt and zero-duplicate requirements remain hard gates.

### Operating constraints

The benchmark must use actual authorized relay action/result exchanges for live acceptance. A fixture, direct call to the execution function, synthetic journal, or local test harness may qualify components but not native end-to-end delivery. Use supported agent interfaces; do not bypass the computer-use restriction on automating the ChatGPT desktop UI. If a live response or deliberate human viewport movement cannot be observed without the Director, mark that specific case unproven and continue all other tests. No unsolicited approval gates. Keep the benchmark and qualification records separate from production payroll information. Commit a public-safe results report to docs/benchmarks with exact revision and date. Preserve prior checkpoints.
