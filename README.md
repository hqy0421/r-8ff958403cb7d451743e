# ReleaseSample

ReleaseSample is an isolated browser performance laboratory for a dispatch-manifest application. Two packaged implementations (classic scanning and indexed aggregation) perform the same deterministic business operation. Engineers collect measurements, compare matched browser conditions, and decide which edition serves a local preview channel.

## Requirements and local entry points

Windows with Python 3.10+ and Node.js 20+, plus an installed Chromium browser (Chrome or Edge). The server and all collectors use Python's standard library and browser APIs. There are no third-party dependencies. The npm lockfile records the empty dependency graph.

From the directory containing this README, run:

```powershell
npm run build
npm test
npm run test:browser
```

The build stages the runnable modules and browser assets in `dist/` and produces their content digests. Start either the source or the staged application using the same command from its directory.

```powershell
python -m desk.cli serve --port 8756
```

Open <http://127.0.0.1:8756/>. Register an experiment, issue a ticket, open the collection tab and return to review the result. Repeat until the collection schedule reports the minimum met. Review the browser conditions, phase costs and each sample's resource timings. A withdrawal removes that observation from subsequent decisions.

The same operations can run from a terminal. The demo starts an ephemeral loopback HTTP server and opens a fresh local Chromium profile for every attempt.

```powershell
python -m desk.cli demo --config samples/dispatch.json
python -m desk.cli list
python -m desk.cli review EXPERIMENT-ID
python -m desk.cli capture EXPERIMENT-ID --width 1280 --height 900
python -m desk.cli promote EXPERIMENT-ID trial 0
python -m desk.cli history trial
python -m desk.cli rollback trial REVISION
python -m desk.cli archive EXPERIMENT-ID --out .local/evidence.json
```

Replace the ID with the experiment from `list` and the revision with the current channel revision. The default store is `.local/experiments.sqlite3`. Pass `--data PATH` before the subcommand to select a separate store. Pass `--browser PATH` to demo, capture or the browser probe when Chrome/Edge is unavailable in a standard location. In the GUI, trial and stable preview links use the build selected by the channel's current revision. Promotion re-evaluates the current experiment inside a write transaction. It requires the channel's current build to match the reference.

## Measurements and evidence

Each capture tab loads the ticket recipe from the service. From the measured start, it dynamically imports the assigned build, generates the same deterministic consignment batch, computes the manifest, commits its table, then waits for two real animation frames. It records the operation marks, Chromium conditions, the Long Tasks observer and same-origin Resource Timing entries completed in that window. Byte totals use transfer size, including the response overhead Chromium reports. The blocking estimate sums the overlap of each long task's over-50ms tail with the operation window.

The current comparison chooses the largest supported group of comparable observations that has coverage of both arms. Its release calculation uses each arm's median and the configured absolute plus percentage margin. The review shows alternative groups, omitted attempts and the per-arm range of observations. Timeouts remain recorded. A fresh Chrome profile per automatic run is used to keep the local cold-loading workflow reproducible. Manual collecting uses the currently active browser conditions.

## Order-aware re-verification

A measurement can depend on which build runs first in the same experiment: the candidate may look fine after the reference has run but be clearly slower when it leads (cold module loading and first-run indexing). Pooling both sequences into one median can hide that effect and still allow a cutover.

Register an experiment with `"order_recheck": true` (the bundled `samples/dispatch.json` enables it, and `desk.cli create`/`demo` accept `--order-recheck`). Collection then tags every ticket with its order (`reference_first` or `candidate_first`) and position (`first`/`second`). Each order needs the planned `minimum` comparable observations on **both arms inside that order**, and promotion re-evaluates the experiment separately for each order:

- Collection fills the reference-first order first, then the candidate-first order. When only one order is complete, the next claim always issues the first (leading) arm of the missing order; if that attempt fails, expires or is disconnected, the same leading arm is offered again on the next claim until it completes.
- Failed, timed-out, withdrawn or disconnected measurements never count toward any order's quota, and one order's completed samples can never fill another order's quota.
- An order whose covered median exceeds the release margin is a stable regression and blocks promotion; the channel cuts over only when **both** orders are independently `eligible`. The promotion receipt records each order's sample ids, medians, limits and verdict.

Experiments without the switch keep the original pooled scheduling and decision behavior.
The sample configurations and browser probe run only the bundled dispatch application. The probe uses actual Chromium observations for three scenes and opens the promoted and reverted pages in Chromium to verify the active build.
