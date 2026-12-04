# V37 gameplay and FPS QA

## What the browser qualification checks

The v37-qualification workflow builds the standalone client, then runs ci/v37-gameplay-inventory.mjs against a normal generated Survival world. The QA-only world uses seed 20261204, render distance 8, and commands solely to prepare deterministic item stacks and placement fixtures. The inventory probe is inactive unless the test harness sets __eaglerAutoTest = 'sp-inventory'.

The automated interaction checks include:

- Full-stack pickup; half-stack pickup from even and odd counts; right-click one-item placement; and item-count conservation.
- Left-button even drag distribution; right-button one-item-per-slot drag distribution; and double-click PICKUP_ALL over multiple matching stacks.
- Shift-click transfer in both directions and number-key hotbar swaps.
- The 2x2 player crafting-table recipe, 3x3 chest and furnace recipes, output collection by ordinary click and shift-click, and ingredient consumption.
- Server-confirmed placement of a crafted block and placing one block from an eight-item stack, verifying the server-reported remaining count.
- Survival mining with a wooden pickaxe: the integrated server confirms a stone block was removed, then the test verifies the resulting cobblestone drop enters the player inventory.

The probe reads live slot IDs/counts from the real menu and reports block placement only after the integrated server has accepted it. This is stronger than merely checking that mouse events were dispatched.

## Eight-chunk mesh-worker A/B

ci/v37-fps-eight-chunk-ab.mjs compares four documented configurations using the same seed, 8-chunk render distance, viewport, and camera/movement timing:

| Mode | URL setting |
|---|---|
| No mesh workers | ?nomesh |
| One mesh worker | ?meshworkers=1 |
| Two mesh workers | ?meshworkers=2 |
| Adaptive | No worker override |

The default test uses a 60-second warm-up, 45-second stationary sample, and 60-second creative-flight sample. It repeats each mode three times and rotates the order between repeats. The JSON and CSV reports include median FPS, 1% low FPS, p95/p99 frame time, frames over 33/50 ms, time to world/terrain readiness, worker selection confirmation, GPU-upload CPU time/backlog, forced-drain delta, queue peaks, heap usage, browser, and WebGL renderer details.

## Run on the actual GPU

Download the built HTML from a successful v37-qualification workflow artifact and place it in a local directory. In that directory, serve the file with:

    python3 -m http.server 4173

In another terminal, install Playwright and its browser if needed:

    npm install --no-save --no-audit --no-fund playwright
    npx playwright install chromium

From the repository checkout, run the same A/B in a headed browser with the browser's default GPU backend. Set V37_BENCH_HEADLESS=0:

    V37_HTML=/absolute/path/to/eaglercraft-26.2-v37.html V37_URL=http://127.0.0.1:4173/eaglercraft-26.2-v37.html V37_BENCH_HEADLESS=0 V37_BENCH_VIEWPORT_WIDTH=1440 V37_BENCH_VIEWPORT_HEIGHT=900 V37_BENCH_DPR=1 V37_BENCH_REPEATS=3 node ci/v37-fps-eight-chunk-ab.mjs

The script writes gameplay-results/fps-eight-chunk-ab.json and gameplay-results/fps-eight-chunk-ab.csv. The default viewport is 1440x900 at DPR 1; set V37_BENCH_VIEWPORT_WIDTH, V37_BENCH_VIEWPORT_HEIGHT, and V37_BENCH_DPR to match the device/browser setup you are comparing. Check environment.renderer and environment.vendor in the JSON. A SwiftShader or other software renderer means the run is not a hardware-GPU measurement. Keep the device plugged in, close unrelated apps/tabs, use the same viewport and DPR for every mode, and let the device cool between repeated runs.

## Interpretation

Do not select a mode based on median FPS alone. Compare 1% lows and p95/p99 frame time together with worker completion, queue pressure, GPU upload backlog/CPU time, forced drains, and memory. A mode that increases chunk throughput but worsens frame-time tails or memory is not automatically better.

The GitHub Actions run uses headless SwiftShader by default. Those numbers are runner regression diagnostics only; they must not be described as FPS gains on the target device. Use the headed run above for GPU-specific comparison. Keep source changes to upload budgets or adaptive worker thresholds evidence-led, and retain the existing regression tests.
