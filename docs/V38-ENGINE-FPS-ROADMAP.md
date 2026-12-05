# V38 Engine and FPS Optimization Roadmap

**Status date:** 2026-12-05  
**Scope:** V37 baseline → V38 candidates: renderer, section snapshot, worker mesh generation, staged GPU upload, and CI performance qualification.

This is the execution plan and decision record. It does not imply that any optimization is merged or that an FPS gain has been demonstrated.

## 1. Objective

Improve real gameplay frame time and terrain throughput without changing world, mesh, lighting, tint, inventory, or block-entity behavior. Prioritize the frame-critical path in this order:

1. Reduce main-thread snapshot work and allocation pressure.
2. Reduce worker-job serialization/deserialization cost and decoded worker memory.
3. Reduce worker meshing/tint lookup time without adding more expensive random-access work.
4. Make result installation and GPU uploads fair, bounded, and resilient under sustained chunk churn.
5. Measure end-to-end eight-chunk gameplay, not just isolated helper timings.

The target is not a larger number in a synthetic microbenchmark at the expense of p95/p99 frame time, load stability, or memory. Every change needs an explicit correctness contract, a focused regression, full engine replay, and paired V37/V38 measurement.

## 2. Current evidence and open gates

### Validated source/regression state

| Change | Area | Current evidence | Runtime status |
|---|---|---|---|
| PR #48 / V38-AP | Count unique tint-mask cells while building snapshots; remove four post-scan population passes | Included in the passing PR #49/#51/#52 full V38 regression stack | No attributable FPS result yet |
| PR #49 / V38-AQ | Retain sparse tint row backing arrays in the two-entry snapshot scratch pool; serialize only active prefixes | Included in full V38 run #129/#130 and passing fast suites | No attributable FPS result yet |
| PR #51 / V38-AR | Reuse palette-list backing storage with an explicit active count; preserve codec bytes and worker prefix semantics | Full V38 run #129 passed; fast run #161 passed | Qualification #56 builds both HTML variants; gameplay test failed; paired A/B was still running at last check |
| PR #52 / V38-AS | Lease bounded block-entity candidate arrays across async CompileTask lifetime; active count and explicit release on completion/cancel/error/fallback | Full V38 run #130 passed; fast run #162 passed | Qualification #57 failed in the standalone-build step; precise failure needs a fresh log/clean rerun |
| PR #50 | Bound staged GPU upload queue scanning/work per render turn | Separate draft branch; review against upload fairness and pending-work telemetry | Not yet accepted on FPS evidence |
| PRs #41–43 | Skip no-op vertex finalization; direct single-slice WebGL upload | Source and regression work is present in the lower renderer stack | Needs paired qualification against the current baseline |

Important distinction: green Java/helper/source regressions establish correctness for the tested cases. They do not establish a frame-rate gain. The current eight-chunk qualification has not yet produced a clean, complete gameplay-plus-A/B result for the full #48→#52 stack.

### Qualification blockers

- **Gameplay harness:** PR #51 qualification run #56 built the V37 baseline and V38 optimized HTML successfully, but the inventory/crafting/stacking/block-placement step failed. The paired A/B step was still running after that failure. Diagnose and fix the failing harness interaction from its final state and screenshot before treating gameplay as qualified.
- **PR #52 standalone build:** qualification run #57 failed in the paired standalone build. The corresponding V38 engine and fast checks passed. Re-run the latest PR #52 head and preserve the compiler/build log; do not infer the cause from the failed step name alone.
- **Benchmark environment:** the hosted Chromium run is headless and uses software rendering (SwiftShader on the hosted runner). Treat its results as same-runner relative comparisons only. It cannot substantiate physical-GPU FPS claims.
- **Measurement completeness:** a partial JSON report is not a completed qualification. All 12 expected paired samples (four modes × three repeats) must be accounted for, and incomplete pairs must remain visibly incomplete.

## 3. Performance qualification contract

Use the existing V37 qualification workflow, eight-chunk paired harness, and paired-summary helper as the canonical path.

### Fixed workload

- Same V37 handoff archive, compiler/audio corrections, test-only browser probe, viewport, browser process, seed, and world state for both variants.
- Eight-chunk render distance; stationary capture and controlled movement capture.
- Four variants: no mesh workers, one mesh worker, two mesh workers, and adaptive worker mode.
- Three paired repeats per mode, alternating baseline and optimized execution in one Chromium process.
- Warm-up before capture; no input during stationary capture; identical scripted movement for movement capture.

### Required metrics

Record each repeat, not only the aggregate:
- stationary and movement FPS;
- 1% low FPS;
- p95 and p99 frame time;
- frames above 33 ms and 50 ms;
- baseline/optimized build size and build status;
- boot-to-terrain-ready time;
- upload CPU p95, pending upload count/bytes/age and partial-upload count;
- worker queue/in-flight telemetry;
- heap usage before/after capture and peak used heap;
- artifact hashes, run ID, commit SHA, browser, renderer backend and runner resource summary.

A report must show median and observed min–max range across the three repeats. Never substitute missing samples with zero or silently drop outliers.

### Go/no-go rule

Keep a performance optimization only when:
1. all correctness and gameplay gates pass;
2. all 12 paired samples are complete;
3. the target mode shows a repeatable improvement larger than run-to-run noise (initial decision threshold: at least **3% median movement FPS gain** or **5% reduction in p95/p99 frame time**);
4. no other mode regresses by more than **2%** in its median movement FPS or tail-frame-time metric; and
5. there is no material regression in boot/terrain-ready time, upload backlog, heap, or worker fairness.

These are project decision thresholds, not claims about observed performance. If results are within noise, keep the optimization only when a separately recorded allocation/memory reduction is meaningful and the complexity is justified. Otherwise revert or simplify it.

## 4. Workstreams and execution order

### Workstream A — establish a clean qualification baseline

**Priority: P0 — unblock before accepting more renderer changes.**

1. Complete and archive the current #51 paired A/B if all samples finish.
2. Diagnose the inventory test failure in the gameplay-inventory harness. Determine whether the issue is test-coordinate/state selection or a real gameplay regression. Use the exact failing operation, last probe and screenshot. Do not weaken the test by skipping the interaction.
3. Re-run qualification on the latest #52 head after confirming the source-field line-break fix is in the generated Java. Capture both baseline and optimized build logs.
4. Make build and gameplay failures fail the qualification clearly; still allow the summarizer to emit an explicit incomplete report for diagnosis.
5. Produce one clean V37 baseline qualification artifact and record its SHA-256, runner and renderer environment.

**Exit:** baseline build, gameplay suite and 12-pair benchmark all complete on one run.

### Workstream B — allocation pressure in snapshot capture

**Priority: P1 — in progress.**

- Complete #48/#49/#51/#52 correctness and ownership review.
- Add counters/diagnostics for snapshot count, tint row active counts, palette count, block-entity candidate count, pool hits/misses, growth events and discarded oversized buffers. Keep telemetry opt-in or test-only; do not add per-cell hot-path logging.
- Validate scratch-pool retention under changing world density and cancellation. Confirm every pooled object has one owner at a time, no snapshot aliases survive release, and capacity is bounded.
- Test sparse and pathological dense sections, including repeated capture with shrinking active prefixes to prove stale tails cannot leak.

**Candidate improvements after measurement:** reuse small per-snapshot temporary arrays; avoid repeated primitive-list conversions; reduce snapshot cell-loop virtual calls; use primitive run caches only where repeated identity patterns are observed.

### Workstream C — worker decode and tint lookup

**Priority: P1/P2 — experimental.**

The current worker decoder expands each of four tint rows to a dense 5,832-int array. A compact sparse representation could reduce decoded memory when masks are sparse, but lookup needs a rank calculation. The experimental branch compact-worker-tint-rows is testing:
- compact set-bit values plus a per-mask-byte prefix-count table for sparse rows;
- direct dense arrays above a density threshold;
- constant-time lookup using the prefix count for the byte plus popcount of lower bits in that byte;
- resolver-identity caching of the decoded row view;
- byte-for-byte/lookup equivalence across sparse, dense, empty, partial-tail, malformed-count and threshold-boundary cases.

Do **not** merge this experiment unless profiling shows that memory/GC savings exceed the extra row lookup cost. Compare tint-heavy terrain and movement captures separately. If worker CPU or p95/p99 frame time worsens, revert the compact path or raise the density threshold.

### Workstream D — worker meshing CPU

**Priority: P2 — profile-guided.**

Instrument phase timings around:
- snapshot capture;
- model-table coverage and worker job encode;
- worker job decode and section-region load;
- block-state/model lookup;
- tint resolution and fluid checks;
- mesh generation and translucent index sorting;
- result encode/decode and main-thread install.

Then prioritize the highest measured inclusive CPU cost. Candidate areas: repeated model lookup, fluid/state predicates, translucent sort/index generation, allocation in result payload serialization, and cache locality in block/tint access. Avoid broad caches without a measured hit rate and explicit lifecycle/reset semantics.

### Workstream E — result scheduling and GPU upload

**Priority: P1/P2 — in parallel with A.**

- Verify bounded upload work per render turn does not starve cutout/translucent lanes behind solid-layer backlogs.
- Use pending bytes, oldest pending age, partial-upload count, and upload CPU p95 to tune fairness and budgets.
- Exercise replacement uploads, cancellation, staging-copy failures, oversized allocations, and recovery. Preserve the rule that a replacement allocation is not made live until upload completion.
- Compare PR #50 and PRs #41–43 only after the benchmark harness is stable.
- Prefer p95/p99 frame-time and backlog-age reductions over raw mean FPS when the change targets stalls.

### Workstream F — CI speed and evidence quality

**Priority: P2.**

- Keep fast Java/source tests independent from the full V38 replay and long paired benchmark.
- Avoid duplicate push + pull-request workflow triggers for the same feature branch.
- Do not cancel an active long A/B run just because a commit is pushed; use branch/PR-scoped concurrency and non-cancelling behavior for qualification.
- Keep one source-of-truth summary helper and artifact layout.
- Upload failure logs, last browser probe, screenshots and partial benchmark JSON even when gameplay or benchmark steps fail.
- Keep full-engine evidence distinct from performance qualification evidence.

## 5. Optimization ledger

| ID | Hypothesis / code path | Expected effect | Required proof | Decision |
|---|---|---|---|---|
| V38-AP (#48) | Count tint-mask population while marking each unique cell | Removes four full mask popcount passes after traversal | Equivalence test + snapshot CPU/alloc metrics + paired frame time | Pending runtime |
| V38-AQ (#49) | Reuse sparse tint backing rows in pooled snapshot scratch | Fewer per-snapshot int-array allocations | Identity reuse, growth/bounds, active-prefix codec tests + allocation counters | Pending runtime |
| V38-AR (#51) | Reuse palette backing array and send active prefix | Removes per-snapshot palette array copy | Codec byte equivalence, active-prefix worker/table coverage, gameplay and paired A/B | Pending clean qualification |
| V38-AS (#52) | Pool block-entity candidate arrays with leases | Fewer per-snapshot long-array allocations | Async ownership, exactly-once release, cancel/error/fallback tests + full suite + paired A/B | Pending clean qualification |
| Compact tint-row experiment | Store sparse tint values and rank table in worker instead of four dense rows | Lower worker heap/GC on sparse sections; possible lookup CPU tradeoff | Dense-vs-sparse lookup equivalence, memory profile, tint-heavy benchmark | Experimental; not accepted |
| V38-AU (#55) | Replace 64-entry linear block-entity buffer pool scan with seven geometric capacity buckets | Bounded best-fit lookup: at most seven bucket probes; same lease semantics and retention cap | Bucket selection/reuse/bounds tests + full engine replay + paired A/B | Pending |
| Staged upload scan (#50) | Bound queue scan per render turn | Lower frame spikes under upload backlog | Per-layer backlog age, p95/p99 frame time, failure/cancellation tests | Pending |

## 6. Required per-PR checklist

- [ ] State the hot path, measured baseline cost, and expected work/allocation removed.
- [ ] Define object/array ownership, lifetime, bounds and reset semantics.
- [ ] Preserve wire format unless a versioned compatibility change is explicitly planned.
- [ ] Add focused tests for empty, minimum, maximum, boundary, malformed, sparse and dense inputs as applicable.
- [ ] Add lifecycle tests for reuse, growth, cancellation, exceptions, worker failure and fallback.
- [ ] Run fast QA and the full V38 engine regression.
- [ ] Run full gameplay QA against both V37 and V38.
- [ ] Complete the 12 paired A/B samples and inspect per-repeat distributions.
- [ ] Update this roadmap with exact run IDs, commit SHA, metrics and go/no-go decision.
- [ ] Keep the PR draft until all required gates pass; merge only after the stack has been reviewed and base/stack dependencies are resolved.

## 7. Immediate next actions

1. Finish the active PR #51 qualification A/B and extract its JSON/summary.
2. Fix the inventory interaction failure without reducing test coverage.
3. Rerun PR #52 full standalone qualification on the latest corrected source and capture the precise build failure if it remains.
4. Re-run the complete paired qualification on the final #52 stack.
5. Only then decide whether V38-AP/AQ/AR/AS should remain, be split, or be reverted based on measured frame time and allocation behavior.
6. Continue the compact tint-row experiment on its own branch; do not stack it into the candidate release until its sparse-vs-dense crossover and lookup cost are measured.
7. Validate V38-AU bucketed candidate buffer lookup under full engine and paired renderer qualification; retain it only if it reduces allocator cost without increasing memory or backlog.

---

**Reporting rule:** future status updates must distinguish source tests, full engine replay, gameplay QA, paired benchmark completeness, measured deltas, and physical-device validation. A green source pipeline is not an FPS result.


## 8. Live execution update — 2026-12-05 16:31 UTC

- **PR #52 latest head:** a92dff8018a2899e195e79ed57a6ebf6100dbab7. V38 engine run #148 passed and fast QA run #180 passed. Qualification run #79 is replaying the paired V37/V38 standalone build; gameplay and A/B steps have not yet run.
- **PR #51 qualification run #56:** both standalone HTML builds and local serving passed. The gameplay suite failed; the eight-chunk paired A/B step continued and had not produced its summary when checked. This remains a release gate.
- **PR #54 / V38-AT compact tint rows:** first full overlay run #153 caught a test-fixture error in the explicit multi-byte order assertion (the test compared against the rank ordinal instead of the value assigned to the cell). The fixture was corrected. The next fast run #186 passed all 28 steps, including TintMaskValueRowTest and resolver row-view lifecycle coverage. Full V38 run #154 passed overlay application and isolated helper tests, then entered V31–V37 replay. Paired qualification run #85 is queued.
- **PR #53:** roadmap documentation is open as a separate draft on main.

No complete, clean 12-pair benchmark report has yet been accepted as evidence. Do not quote a V38 FPS gain or merge any of these drafts on source-regression results alone.


## 9. Live execution update — 2026-12-05 16:33 UTC

- **PR #52 / V38-AS:** latest head a92dff8018a2899e195e79ed57a6ebf6100dbab7 still has passing full V38 run #148 and fast run #180. Qualification #79 is currently in the paired standalone build step; its gameplay and A/B outcomes are not yet known.
- **PR #51 qualification #56:** baseline and optimized builds and serving passed; gameplay automation failed; alternating A/B is still running. Do not treat its eventual A/B summary as release qualification while gameplay remains failed.
- **PR #54 / V38-AT:** fast run #188 passed all 28 steps. Full run #154 confirmed the compact row helper tests passed but exposed an inherited source-guard mismatch. The next attempt #155 revealed that the guard patch was targeting a file later regenerated by the overlay. The patch now updates the generated guard template itself; full run #156 is applying the corrected overlay. Qualification #87 is pending.
- **PR #53:** roadmap remains an open draft on main.

The compact tint-row experiment has no accepted runtime result. Its added rank lookup may trade worker CPU for heap reduction; retain it only if the paired benchmark and memory/GC evidence justify that trade.


## 10. Live execution update — 2026-12-05 16:39 UTC

- **PR #54 / V38-AT compact worker tint rows:** full V38 engine regression run #158 passed, including all V31–V37 source suites and GPU upload integration; fast QA run #190 passed. Paired qualification run #89 is pending. This is source/regression success, not yet a measured FPS or end-to-end gameplay win.
- **PR #55 / V38-AU bucketed block-entity candidate pool:** open draft, stacked on #52. Fast QA run #191 passed. Full V38 run #159 and paired qualification run #90 are in progress. The allocator now probes at most seven geometric capacity buckets rather than scanning up to 64 retained arrays.
- **PR #52 / V38-AS:** full V38 run #148 and fast run #180 passed. Qualification #79 is still in standalone paired build step 17; gameplay/A-B outcomes are not yet known.
- **PR #51 qualification #56:** both standalone HTML builds passed; gameplay step 21 failed, and the A/B step 22 is still in progress. Treat any eventual A/B report as diagnostic only until gameplay passes.
- **PR #53:** roadmap documentation remains an open draft on main.

No clean full gameplay-plus-12-pair performance report has been accepted. Hosted headless/software-renderer measurements remain relative-only and cannot support physical-GPU FPS claims.


## 11. Live execution update — 2026-12-05 16:40 UTC

- **PR #54 / V38-AT:** full V38 run #158 passed the engine overlay, V31–V37 source replay, and GPU upload integration; fast QA #190 passed. The paired qualification is still pending/not complete, so the compact representation remains experimental.
- **PR #55 / V38-AU:** full V38 run #159 passed; fast QA #191 passed. Paired qualification #90 is running and has reached official audio-object verification. The allocator uses seven geometric buckets (4, 8, 16, 32, 64, 128, 256), chooses the smallest fitting bucket, and keeps the existing 64-array/256-entry caps. No FPS delta is known.
- **PR #52 / V38-AS:** full V38 #148 and fast QA #180 passed, but qualification #79 is still at the paired standalone build. This is not yet a clean gameplay/FPS pass.
- **PR #51:** qualification #56 still has a gameplay-test failure and a running A/B step. Its paired results cannot satisfy release acceptance while gameplay is failing.
- **PR #53:** roadmap branch compares cleanly with main (four commits ahead, no base drift) and the documentation PR is mergeable.


## 12. Live execution update — 2026-12-05 16:49 UTC

- **PR #56 — V37 baseline cache:** fast cache-regression run #192 passed; full V38 run #160 passed. Qualification run #91 completed the restore action and is now building the paired HTML. Restore-step success alone does not prove a warm cache hit; inspect logs for `V37 baseline restored from verified cache` and `V37_BASELINE_BUILD_STATUS=cache-hit`. If this is a cold miss, it should build and save the baseline; a second run is still needed to prove reuse.
- **PR #55 / V38-AU:** full V38 run #159 and fast run #191 passed. Qualification #90 was still building the paired HTML.
- **PR #54 / V38-AT:** full V38 #158 and fast #190 passed; paired qualification has not yet produced an accepted result.
- **PR #52 / V38-AS:** full V38 #148 and fast #180 passed. The older qualification run #57 (older head `1029dda...`) failed compiling because `BlockEntityPositionBufferPool.release(long[])` was not public; that failure predates the current #52 head, where the method is public and full-engine checks passed. The current-head qualification #79 must be judged on its own result.
- **PR #51 qualification #56:** baseline/optimized build passed, gameplay suite failed, and A/B step 22 was still active. Its A/B data is diagnostic only until gameplay passes.
- **Gameplay automation:** the current #52 branch contains fail-fast integer slot validation that prints the caller stack for undefined menu indices. The fresh qualification run must capture that output if the failure recurs; do not weaken inventory coverage.

The baseline cache workflow changes are deliberately conservative: a cold miss runs the original V37 baseline build, computes a checksum, and saves the HTML; only a later exact-key hit with a matching checksum skips the baseline build.

## 13. Qualification pipeline optimization — 2026-12-05 16:54 UTC

- **PR #56 — cache immutable V37 qualification inputs:** adds two independently keyed caches. First, the V37 baseline standalone HTML plus SHA-256 sidecar, fingerprinted by the pinned handoff and all preparation scripts/patches. Second, the official Mojang 26.2 audio object store, keyed by the pinned asset-index SHA-1 and the audio-preparation script hash.
- The baseline cache verifies the sidecar before use and falls back to the original V37 build on any miss/mismatch. The audio preparer already validates each cached object by expected byte length and SHA-1, removes bad objects, and fetches missing ones. Audio cache writes are gated on successful preparation and both cache saves are non-blocking.
- Fast cache-lifecycle/static run #198 passed on the pre-audio-cache head; run #196 also passed the first baseline-cache tests. The latest audio-cache head is running fast run #198/#199 sequence and full V38 runs #165/#166; qualification #98 is queued after a YAML duplicate-key error was fixed. The invalid workflow runs #95/#96 had no jobs due duplicate `continue-on-error` keys and are superseded.
- First cold qualification run #91 has completed audio preparation and the baseline cache restore action, and remains in the paired build step. The restore action's `success` conclusion alone does not show whether it was a cache hit. Inspect log markers for `V37_BASELINE_BUILD_STATUS=cache-hit`; a second run is still required to prove the warm baseline and audio caches.
- PR #55's full-engine and fast-QA checks passed (#159/#191); paired qualification #90 remains in the standalone build step. PR #54's full-engine and fast-QA checks passed (#158/#190); paired qualification has not yet yielded a complete report.
- PR #52's current-head full-engine/fast-QA checks passed (#148/#180), but its current paired build #79 remains stuck at build. An older #57 run failed compiling because the earlier branch head exposed package-private `BlockEntityPositionBufferPool.release`; that issue is corrected on the current PR52 head.
- PR #51 qualification #56 built both HTML files and started the renderer A/B, but gameplay step 21 failed. Any A/B output from that run remains diagnostic until a fresh gameplay pass.

**Acceptance:** the CI caches are proven only after one cold run populates them and a second run logs both a verified baseline cache hit and valid SHA-1 object-cache reuse. No real elapsed-time saving or FPS gain is claimed yet.

## 14. Live execution update — 2026-12-05 16:55 UTC

- **PR #56 / cache stack:** latest fast QA #198 passed; latest full V38 engine regression #166 passed. Qualification #91 is still at the combined baseline+optimized standalone build step after a successful baseline-cache restore action. The log endpoint is unavailable while the job is running, so cache-hit state and cache-save completion are not yet confirmed. Qualification #98 was queued on the latest cache/audio-cache code; it must be checked for a valid warm baseline cache hit after #91 saves.
- **PR #56 cache correctness:** both cache keys now fingerprint their immutable inputs; baseline restore is SHA-256-verified with build fallback; audio objects are revalidated by the existing preparer against asset-index size and SHA-1 before reuse. Both cache saves are non-blocking. The fast regression covers restore/save symmetry, cache-key inputs, step order, failure fallback, audio object integrity and duplicate-key avoidance.
- **PR #55 / V38-AU:** full engine #159 and fast #191 passed. Paired qualification #90 remains in the build step; no measured allocator time or FPS delta yet.
- **PR #52 / V38-AS:** current-head engine #148 and fast #180 passed; qualification #79 remains in the paired build step. An older run #57 failed on the non-public release method before the current head and is not current evidence.
- **PR #51 qualification #56:** gameplay step 21 failed; paired renderer A/B step 22 remained in progress. Do not accept its metrics while gameplay is red.

**No accepted FPS uplift has been measured.** The next performance decision remains gated on a clean gameplay run and a complete 12-pair benchmark summary.
## 15. Compact worker tint rows and the current execution stack — 2026-12-05 17:25 UTC

### V38-AT / PR #59 — compact worker tint row experiment

- **Fast QA:** run #209 passed on the guard-corrected head.
- **Full V38 engine replay:** run #175 passed on the guard-corrected head. This includes the V38 overlay and focused compact-row equivalence test, followed by the V31–V37 source regression suites and GPU upload allocator integration.
- The earlier #171/#172 failures were test/guard integration issues: first an incorrect per-cell test expectation; next a stale resolver-cache grep string; then a V37 GPU source-guard declaration-order/omission for the decoded tint-row slice. Each was corrected without relaxing coverage.
- TintMaskValueRowTest passes against the dense reference for the 5,832-cell production row, empty and edge rows, partial-tail rows, malformed counts, LSB-first order, and 12 densities from 1% to 100%. Sparse rows use compact values and byte-prefix ranks at density <=50%; denser rows remain direct dense arrays.
- **Paired qualification:** run #108 is pending/queued on the current PR head. Earlier run #103/#104 are superseded or on older commits. No FPS/GC benefit is accepted until #108 produces a clean gameplay run and all 12 paired measurements.

### New/parallel branches

| PR | Change | Source/fast evidence | Qualification |
|---|---|---|---|
| #55 / V38-AU | Seven geometric buckets for the bounded block-entity buffer pool; at most seven bucket probes rather than scanning all retained arrays | Full V38 #159 and fast QA #191 passed | Run #90 remains in paired standalone build; no throughput result yet |
| #56 | Cache immutable V37 baseline HTML and validated audio objects to avoid repeating expensive preparation/build work | Full V38 #166 and fast/cache lifecycle checks passed | Run #98 queued; earlier cold run #91 is still building. A warm cache hit must be demonstrated by the explicit checksum/cache-hit marker |
| #57 / V38-AV | Skip palette/block-state fluid lookup for the already prechecked fluidless 16-cube (4,096 cells); retain state-based fallback for all 1,736 border cells | Full engine #170 and fast QA #202 passed | Run #102 is still in paired standalone build; no performance result yet |
| #58 | Fix gameplay harness findSlot/findEmptySlot being declared async while used synchronously; add fail-fast menu-index validation | Fast static QA #203 passed | Harness correction is present in the #52/#59 base path; full paired gameplay still needs to pass |

### Current blockers and order

1. **Qualification:** #108 is the current PR #59 qualification. Ensure the gameplay suite passes before treating its renderer A/B as acceptance evidence. The earlier #51 gameplay failure was caused by asynchronous slot helpers returning Promises where the harness expected synchronous values; that implementation defect is corrected on the current #52/#59 source path.
2. **Cache proof:** verify PR #56 first populates the V37 baseline/audio caches, then a subsequent run reports checksum-verified baseline cache hit and validated audio-object reuse. Do not claim saved wall time from cache restore-step success alone.
3. **Runtime decisions:** compare #55 bucketed buffer pool, #57 fluid fast path, and #59 compact tint rows only from complete paired samples with the same workload. Keep compact tint rows only if heap/GC improves without violating the CPU and p95/p99 gates in section 3.
4. **Stack hygiene:** keep experiments as drafts until their bases are validated and performance evidence is complete. PR #54's earlier branch-drift duplicate was closed; #59 is the canonical compact-row branch.

**Current claim boundary:** PR #59 has passed full source/engine regression and fast QA. The eight-chunk paired performance result and physical-device renderer validation are still unproven.

## 16. Live execution update — 2026-12-05 18:32 UTC

### P0 qualification reliability and candidate status

- **PR #58 — gameplay inventory harness repair + V38-AV:** the synchronous `findSlot()` / `findEmptySlot()` fix is present; fast static QA run #212 and V38-C staged-upload regression run #178 passed. Qualification run #111 (Actions run `47547855507`) has passed archive verification, pristine and corrected V31–V37 source replay, official audio verification, and harness syntax checks. It remains in the paired V37/V38 standalone-build step. The gameplay interaction suite and A/B have not run yet.
- **PR #59 — compact worker tint rows:** fast static QA #209 and full V38 renderer/worker regression #175 passed on head `8585771f66dc940758793c4bb6d41342d3282c39`. Qualification #108 (run `47547589075`) remains in the paired standalone-build step. The compact representation remains experimental; no worker heap/GC or FPS benefit is established.
- **PR #60 — cached worker center bounds:** fast static QA #215 and V38-C regression #181 passed on head `bcad10dea4f76f305d7e7831573ec07ba246905e`. Qualification #114 (run `47548859660`) remains in the paired standalone-build step. No runtime benefit is established.
- **PR #61 — Gradle Maven Central mirror:** fast static QA #222 and V38-C regression #188 passed on head `c1cb08773a2d743224aa376213c7c5e72b2b9105`. The current qualification #122 (run `47549627797`) passed mirror smoke, archive verification, both V31–V37 source replays, official audio-object verification, and harness syntax checks; it remains in the paired standalone-build step. The smoke verifies the Foojay plugin marker fallback and Teavm artifact resolution through the GCS mirror.
- **PR #62 — non-cancelling long qualification:** sets the qualification workflow to `cancel-in-progress: false` while retaining its PR-ref concurrency group, and adds a static regression guard. The corrected latest static run #225 (Actions run `47554271184`) passed all 35 steps. The initial guard attempts failed because the Actions expression was interpolated before the shell ran; the guard was corrected to match the stable `github[.]ref` token without embedding an expandable expression. Live Actions behavior confirms the active qualification run #123 (run `47554133833`) remained in progress across subsequent commits; the most recent qualification #125 (run `47554271166`) is queued, and superseded pending run #124 was cancelled. This is not a completed qualification result.

### Gate summary

- **Archive integrity, 54,123-entry manifest, delivery checksums:** passed on the active #58/#61 qualification paths.
- **V31–V37 source replay, before and after the minimal source corrections:** passed on #58/#61 qualification paths.
- **V38 source/engine checks:** passing on the candidate PRs listed above; this is correctness evidence, not a performance result.
- **Standalone paired build:** still running for #58–#61 and #62 run #123.
- **Inventory/crafting/stacking/placement/mining gameplay:** not yet re-run to completion on the repaired harness.
- **Eight-chunk paired benchmark:** no accepted complete 12-sample report yet.
- **Hardware-GPU validation:** not available from headless SwiftShader CI. A headed run on the target device is still required.
- **Lean standalone size:** the documented 128,150,017-byte candidate remains above the 76,000,000-byte policy target; no size-gate pass is claimed.
- **Source provenance:** retain `SOURCE/project/receipt.json` and verify source/binary lineage before any drop-in distribution.

Keep all candidate PRs in draft state until their relevant correctness, gameplay and paired-performance gates are complete. No V38 FPS uplift is claimed.

## Execution update — 2026-12-05, 19:14 UTC

### V38-AX: unified BlockModelLighter position cache (PR #64)

A new draft experiment replaces the two separate 100-entry linked position maps in BlockModelLighter.Cache with one 512-slot open-addressed primitive table. It stores packed brightness and shade brightness under shared position keys while retaining independent 100-entry FIFO windows for each value type. SectionCompiler's enable/disable lifecycle is unchanged; disable() clears the unified table at the existing per-section boundary.

The helper's deterministic differential test compares 250,000 operations against two independent LinkedHashMap reference models and covers disjoint windows, shared-key eviction, no FIFO refresh on update, hash collisions, tombstone reuse and clear/reset. The fast regression passed on run #228 after correcting one test-fixture key collision. The full V38 overlay applied the renderer rewrite and ran the new differential test successfully twice in run #193, but that run still failed its final workflow gate because the descriptive V38-AX summary marker was not emitted from the overlay itself. The marker is now emitted directly after the BlockModelLighter.java rewrite; the corrected full run #196 is in progress. Fast run #233 is also in progress. Paired qualification run #132 is queued.

**Decision:** experimental only. No frame-time or FPS gain has been demonstrated. Keep the PR draft until the current full V38 run, repaired gameplay qualification, and complete 12-pair V37/V38 report pass. Compare p95/p99 frame time and worker CPU as well as median FPS; the primitive table's extra probe/hash work could offset the reduced linked-map overhead.

### Current qualification status

- PR #64 / V38-AX: fast differential test passed on the corrected fixture; latest fast #233, full V38 #196 and paired qualification #132 are active or queued.
- The preceding full run #193 showed the V38-AX test and all earlier isolated regressions passing, but failed the final output-marker gate. This is a workflow evidence issue now corrected, not yet a fully green engine run.
- Qualification #111 reached the alternating paired A/B step after the gameplay inventory step failed. The repaired synchronous slot-helper branch is PR #58; its qualification is still needed to establish a clean gameplay pass.
- Qualification runs #122 and #123 are still in standalone paired-build steps; #125 remains queued. These do not yet provide a complete 12-pair report.
- No physical-GPU validation has been performed. Hosted headless Chromium measurements are only same-runner relative data.



### V38-AX verification update — 2026-12-05, 19:20 UTC

The current PR #64 head is commit 7efc9b0399d208e61edf073a150151c8f94cd237.

- **Fast QA #241 / run 47558821842:** passed.
- **Full V38 engine #204 / run 47558821854:** passed. This includes the V38 overlay, all V31–V37 source regression suites, V37 GPU upload allocator integration, source guards, renderer/worker source snapshot, and evidence artifact upload. Artifact: v38c-engine-regression-204-1 (artifact ID 15949291354).
- **Paired V37/V38 qualification #140 / run 47558821821:** pending. No gameplay-qualified, complete 12-pair comparison is available yet.
- **Performance result:** pending. The unified cache remains experimental until the paired benchmark establishes whether its primitive-table lookup cost improves or regresses frame time and worker CPU.

The V37 source guard initially failed because it searched for one concatenated print string in Java source. That guard now checks the operation count, two independent FIFO reference maps, and the collision/tombstone/reset coverage independently. The complete V31–V37 replay has subsequently passed.
