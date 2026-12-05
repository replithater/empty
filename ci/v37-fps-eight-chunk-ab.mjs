import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright';
import { collectValidFrameIntervals } from './v37-fps-sample-policy.mjs';

const baselineHtml = process.env.V37_BENCH_BASELINE_HTML || null;
const optimizedHtml = process.env.V38_BENCH_OPTIMIZED_HTML || null;
const pairedVariants = Boolean(baselineHtml && optimizedHtml);
const singleHtml = process.env.V37_HTML || baselineHtml || optimizedHtml;
if (pairedVariants) {
  for (const [label, file] of [['V37 baseline', baselineHtml], ['V38 optimized', optimizedHtml]]) {
    if (!fs.existsSync(file)) throw new Error(label + ' HTML does not exist: ' + file);
  }
} else if (!singleHtml || !fs.existsSync(singleHtml)) {
  throw new Error('V37_HTML must identify a built standalone HTML, or both paired variant paths must be supplied');
}

const WARMUP_MS = Number(process.env.V37_BENCH_WARMUP_MS || 60000);
const STATIONARY_MS = Number(process.env.V37_BENCH_STATIONARY_MS || 45000);
const MOVEMENT_MS = Number(process.env.V37_BENCH_MOVEMENT_MS || 60000);
const REPEATS = Number(process.env.V37_BENCH_REPEATS || 3);
const MIN_PHASE_FRAME_SAMPLES = Number(process.env.V37_BENCH_MIN_PHASE_FRAME_SAMPLES || 8);
const MAX_VALID_FRAME_MS = Number(process.env.V37_BENCH_MAX_FRAME_MS || 30000);
const HEADLESS = !['0', 'false', 'no'].includes(String(process.env.V37_BENCH_HEADLESS || '1').toLowerCase());
const VIEWPORT_WIDTH = Number(process.env.V37_BENCH_VIEWPORT_WIDTH || 1440);
const VIEWPORT_HEIGHT = Number(process.env.V37_BENCH_VIEWPORT_HEIGHT || 900);
const DEVICE_SCALE_FACTOR = Number(process.env.V37_BENCH_DPR || 1);
const OUT = process.env.V37_BENCH_OUT || 'gameplay-results/fps-eight-chunk-ab.json';
const CSV_OUT = process.env.V37_BENCH_CSV_OUT || OUT.replace(/\.json$/i, '.csv');
const PAIRED_CSV_OUT = process.env.V37_BENCH_PAIRS_CSV_OUT || OUT.replace(/\.json$/i, '.paired.csv');
function baseUrlForHtml(htmlPath) {
  return process.env.V37_URL || ('http://127.0.0.1:4173/' + path.basename(htmlPath));
}
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

function percentile(sorted, q) {
  if (!sorted.length) return null;
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1));
  return sorted[index];
}

function summarize(frames) {
  const valid = collectValidFrameIntervals(frames, MAX_VALID_FRAME_MS).sort((a, b) => a - b);
  if (!valid.length) return { samples: 0 };
  const p50 = percentile(valid, 0.50);
  const p95 = percentile(valid, 0.95);
  const p99 = percentile(valid, 0.99);
  const worstOnePercent = valid.slice(Math.max(0, Math.floor(valid.length * 0.99)));
  const lowMean = worstOnePercent.reduce((a, b) => a + b, 0) / Math.max(1, worstOnePercent.length);
  return {
    samples: valid.length,
    medianFrameMs: p50,
    p95FrameMs: p95,
    p99FrameMs: p99,
    worstFrameMs: valid[valid.length - 1],
    medianFps: 1000 / p50,
    onePercentLowFps: 1000 / lowMean,
    framesOver33ms: valid.filter(x => x > 33).length,
    framesOver50ms: valid.filter(x => x > 50).length
  };
}

function primitiveSnapshot(obj) {
  if (!obj || typeof obj !== 'object') return null;
  const out = {};
  for (const [key, value] of Object.entries(obj)) {
    if (['number', 'boolean', 'string'].includes(typeof value) || value === null) out[key] = value;
  }
  return out;
}

async function command(page, value) {
  await page.keyboard.press('t');
  await page.keyboard.type(value, { delay: 1 });
  await page.keyboard.press('Enter');
  await wait(1000);
}

function modeUrl(mode, baseUrl) {
  const u = new URL(baseUrl);
  if (mode === 'nomesh') u.searchParams.set('nomesh', '');
  else if (mode === 'meshworkers=1') u.searchParams.set('meshworkers', '1');
  else if (mode === 'meshworkers=2') u.searchParams.set('meshworkers', '2');
  return u.toString();
}

async function startFrameProbe(page) {
  await page.evaluate(() => {
    window.__v37FrameSamples = [];
    window.__v37FrameLast = 0;
    const sample = now => {
      if (!window.__v37FrameProbeRunning) return;
      if (window.__v37FrameLast > 0) {
        window.__v37FrameSamples.push(now - window.__v37FrameLast);
        if (window.__v37FrameSamples.length > 30000) window.__v37FrameSamples.shift();
      }
      window.__v37FrameLast = now;
      requestAnimationFrame(sample);
    };
    window.__v37FrameProbeRunning = true;
    requestAnimationFrame(sample);
  });
}

async function startWorkerTelemetry(page) {
  await page.evaluate(() => {
    window.__v37WorkerSamples = [];
    window.__v37WorkerProbeTimer = setInterval(() => {
      const pool = window.__meshWorkerPool;
      const sample = { atMs: performance.now() };
      if (pool) {
        for (const [key, value] of Object.entries(pool)) {
          if (value === null || ['number', 'boolean', 'string'].includes(typeof value)) {
            sample[key] = value;
          }
        }
      }
      if (performance.memory) {
        sample.usedHeapBytes = performance.memory.usedJSHeapSize || 0;
        sample.heapLimitBytes = performance.memory.jsHeapSizeLimit || 0;
      }
      window.__v37WorkerSamples.push(sample);
      if (window.__v37WorkerSamples.length > 1200) window.__v37WorkerSamples.shift();
    }, 1000);
  });
}

async function stopAndReadWorkerTelemetry(page) {
  return page.evaluate(() => {
    if (window.__v37WorkerProbeTimer) clearInterval(window.__v37WorkerProbeTimer);
    window.__v37WorkerProbeTimer = null;
    return window.__v37WorkerSamples ? window.__v37WorkerSamples.slice() : [];
  });
}

function percentileValue(values, q) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!sorted.length) return null;
  return sorted[Math.min(sorted.length - 1, Math.max(0, Math.ceil(q * sorted.length) - 1))];
}

function summarizeWorkerTelemetry(samples) {
  const values = key => samples.map(x => Number(x[key])).filter(Number.isFinite);
  const max = key => {
    const a = values(key);
    return a.length ? Math.max(...a) : null;
  };
  const mean = key => {
    const a = values(key);
    return a.length ? a.reduce((sum, x) => sum + x, 0) / a.length : null;
  };
  const forced = values('forcedGpuUploadDrains');
  return {
    samples: samples.length,
    peakPendingGpuUploadBytes: max('pendingGpuUploadBytes'),
    meanGpuUploadCpuMs: mean('gpuUploadCpuMs'),
    p95GpuUploadCpuMs: percentileValue(values('gpuUploadCpuMs'), 0.95),
    peakGpuUploadBytesPerSample: max('gpuUploadBytes'),
    meanGpuUploadBytesPerSample: mean('gpuUploadBytes'),
    forcedGpuUploadDrainDelta: forced.length > 1 ? Math.max(0, forced[forced.length - 1] - forced[0]) : (forced[0] ?? null),
    peakQueuedSections: max('queuedSections'),
    peakQueuedResults: max('queuedResults'),
    peakDispatcherInFlight: max('dispatcherInFlight'),
    peakUsedHeapBytes: max('usedHeapBytes'),
    peakHeapLimitBytes: max('heapLimitBytes'),
    lastFrameP95Ms: values('frameP95Ms').at(-1) ?? null,
    lastFrameP99Ms: values('frameP99Ms').at(-1) ?? null
  };
}

function toCsv(rows) {
  const columns = [
    ['variant', 'variant'], ['mode', 'mode'], ['repeat', 'repeat'], ['seed', 'settings.seed'],
    ['renderDistance', 'settings.renderDistance'], ['simulationDistance', 'settings.simulationDistance'],
    ['userAgent', 'environment.userAgent'], ['hardwareConcurrency', 'environment.hardwareConcurrency'],
    ['deviceMemoryGb', 'environment.deviceMemoryGb'], ['webglRenderer', 'environment.renderer'],
    ['timeToWorldTerrainReadyMs', 'timeToWorldTerrainReadyMs'],
    ['stationaryMedianFps', 'stationary.medianFps'],
    ['stationaryOnePercentLowFps', 'stationary.onePercentLowFps'],
    ['stationaryP95FrameMs', 'stationary.p95FrameMs'], ['stationaryP99FrameMs', 'stationary.p99FrameMs'],
    ['stationaryFramesOver33ms', 'stationary.framesOver33ms'],
    ['stationaryFramesOver50ms', 'stationary.framesOver50ms'],
    ['movementMedianFps', 'movement.medianFps'],
    ['movementOnePercentLowFps', 'movement.onePercentLowFps'],
    ['movementP95FrameMs', 'movement.p95FrameMs'], ['movementP99FrameMs', 'movement.p99FrameMs'],
    ['movementFramesOver33ms', 'movement.framesOver33ms'],
    ['movementFramesOver50ms', 'movement.framesOver50ms'],
    ['peakPendingGpuUploadBytes', 'workerTelemetry.peakPendingGpuUploadBytes'],
    ['meanGpuUploadCpuMs', 'workerTelemetry.meanGpuUploadCpuMs'],
    ['p95GpuUploadCpuMs', 'workerTelemetry.p95GpuUploadCpuMs'],
    ['peakGpuUploadBytesPerSample', 'workerTelemetry.peakGpuUploadBytesPerSample'],
    ['forcedGpuUploadDrainDelta', 'workerTelemetry.forcedGpuUploadDrainDelta'],
    ['peakUsedHeapBytes', 'workerTelemetry.peakUsedHeapBytes'],
    ['workerModeConfirmed', 'modeCheck.confirmed'], ['pageErrorCount', 'pageErrors']
  ];
  const csvValue = value => {
    const text = value === null || value === undefined ? '' : String(value);
    return /[",\n]/.test(text) ? '"' + text.replace(/"/g, '""') + '"' : text;
  };
  const get = (row, key) => key.split('.').reduce((value, part) =>
    value == null ? undefined : value[part], row);
  return [
    columns.map(([header]) => header).join(','),
    ...rows.filter(row => !row.failed).map(row =>
      columns.map(([, key]) => csvValue(get(row, key))).join(','))
  ].join('\n') + '\n';
}

function pairedImprovementPct(baseline, optimized, higherIsBetter) {
  const before = Number(baseline);
  const after = Number(optimized);
  if (!Number.isFinite(before) || !Number.isFinite(after) || before === 0) return null;
  return (higherIsBetter ? after - before : before - after) / Math.abs(before) * 100;
}

function buildPairedComparisons(runs, modes, repeats, minFrameSamples) {
  const pairs = [];
  for (let repeat = 1; repeat <= repeats; repeat++) {
    for (const mode of modes) {
      const baseline = runs.find(run => !run.failed && run.variant === 'v37-baseline'
        && run.mode === mode && run.repeat === repeat);
      const optimized = runs.find(run => !run.failed && run.variant === 'v38-optimized'
        && run.mode === mode && run.repeat === repeat);
      if (!baseline || !optimized) {
        pairs.push({ mode, repeat, complete: false });
        continue;
      }
      const phaseSummary = phase => {
        const before = baseline[phase] || {};
        const after = optimized[phase] || {};
        return {
          baselineSamples: Number(before.samples) || 0,
          optimizedSamples: Number(after.samples) || 0,
          medianFpsImprovementPct: pairedImprovementPct(before.medianFps, after.medianFps, true),
          onePercentLowImprovementPct: pairedImprovementPct(before.onePercentLowFps, after.onePercentLowFps, true),
          p95FrameTimeReductionPct: pairedImprovementPct(before.p95FrameMs, after.p95FrameMs, false),
          p99FrameTimeReductionPct: pairedImprovementPct(before.p99FrameMs, after.p99FrameMs, false),
          framesOver33msFewer: Number.isFinite(before.framesOver33ms) && Number.isFinite(after.framesOver33ms)
            ? before.framesOver33ms - after.framesOver33ms : null,
          framesOver50msFewer: Number.isFinite(before.framesOver50ms) && Number.isFinite(after.framesOver50ms)
            ? before.framesOver50ms - after.framesOver50ms : null
        };
      };
      const baselineStationarySamples = Number(baseline.stationary?.samples) || 0;
      const optimizedStationarySamples = Number(optimized.stationary?.samples) || 0;
      const baselineMovementSamples = Number(baseline.movement?.samples) || 0;
      const optimizedMovementSamples = Number(optimized.movement?.samples) || 0;
      const incompleteReasons = [];
      if (baselineStationarySamples < minFrameSamples || optimizedStationarySamples < minFrameSamples) {
        incompleteReasons.push('stationary-frame-samples-below-minimum');
      }
      if (baselineMovementSamples < minFrameSamples || optimizedMovementSamples < minFrameSamples) {
        incompleteReasons.push('movement-frame-samples-below-minimum');
      }
      if (mode !== 'nomesh' && (baseline.modeCheck?.confirmed !== true || optimized.modeCheck?.confirmed !== true)) {
        incompleteReasons.push('worker-mode-not-confirmed');
      }
      if ((Number(baseline.pageErrors) || 0) > 0 || (Number(optimized.pageErrors) || 0) > 0) {
        incompleteReasons.push('browser-page-errors');
      }
      pairs.push({
        mode,
        repeat,
        complete: incompleteReasons.length === 0,
        incompleteReasons,
        frameSamples: {
          baseline: { stationary: baselineStationarySamples, movement: baselineMovementSamples },
          optimized: { stationary: optimizedStationarySamples, movement: optimizedMovementSamples }
        },
        terrainReadyMsReductionPct: pairedImprovementPct(
          baseline.timeToWorldTerrainReadyMs, optimized.timeToWorldTerrainReadyMs, false),
        stationary: phaseSummary('stationary'),
        movement: phaseSummary('movement'),
        uploadCpuP95ReductionPct: pairedImprovementPct(
          baseline.workerTelemetry?.p95GpuUploadCpuMs, optimized.workerTelemetry?.p95GpuUploadCpuMs, false),
        pendingUploadPeakReductionPct: pairedImprovementPct(
          baseline.workerTelemetry?.peakPendingGpuUploadBytes,
          optimized.workerTelemetry?.peakPendingGpuUploadBytes, false),
        usedHeapPeakReductionPct: pairedImprovementPct(
          baseline.workerTelemetry?.peakUsedHeapBytes, optimized.workerTelemetry?.peakUsedHeapBytes, false),
        baselinePageErrors: baseline.pageErrors,
        optimizedPageErrors: optimized.pageErrors,
        baselineWorkerModeConfirmed: baseline.modeCheck?.confirmed ?? null,
        optimizedWorkerModeConfirmed: optimized.modeCheck?.confirmed ?? null
      });
    }
  }
  return pairs;
}

function toPairedCsv(pairs) {
  const fields = [
    'mode','repeat','complete','terrainReadyMsReductionPct',
    'stationary.medianFpsImprovementPct','stationary.onePercentLowImprovementPct',
    'stationary.p95FrameTimeReductionPct','stationary.p99FrameTimeReductionPct',
    'stationary.framesOver33msFewer','stationary.framesOver50msFewer',
    'movement.medianFpsImprovementPct','movement.onePercentLowImprovementPct',
    'movement.p95FrameTimeReductionPct','movement.p99FrameTimeReductionPct',
    'movement.framesOver33msFewer','movement.framesOver50msFewer',
    'uploadCpuP95ReductionPct','pendingUploadPeakReductionPct','usedHeapPeakReductionPct',
    'baselinePageErrors','optimizedPageErrors',
    'baselineWorkerModeConfirmed','optimizedWorkerModeConfirmed'
  ];
  const csvValue = item => {
    const raw = item === null || item === undefined ? '' : String(item);
    return /[",\n]/.test(raw) ? '"' + raw.replace(/"/g, '""') + '"' : raw;
  };
  const get = (pair, field) => field.split('.').reduce((current, key) =>
    current == null ? undefined : current[key], pair);
  return [
    fields.join(','),
    ...pairs.map(pair => fields.map(field => csvValue(get(pair, field))).join(','))
  ].join('\n') + '\n';
}

async function getFrameSamples(page) {
  return page.evaluate(() => window.__v37FrameSamples ? window.__v37FrameSamples.slice() : []);
}

async function getEnvironment(page) {
  return page.evaluate(() => {
    let renderer = null;
    let vendor = null;
    try {
      const canvas = document.querySelector('#game_frame canvas') || document.querySelector('canvas');
      const gl = canvas && (canvas.getContext('webgl2') || canvas.getContext('webgl'));
      if (gl) {
        const ext = gl.getExtension('WEBGL_debug_renderer_info');
        if (ext) {
          renderer = gl.getParameter(ext.UNMASKED_RENDERER_WEBGL);
          vendor = gl.getParameter(ext.UNMASKED_VENDOR_WEBGL);
        }
      }
    } catch (_) {}
    const pool = window.__meshWorkerPool;
    return {
      userAgent: navigator.userAgent,
      platform: navigator.platform,
      hardwareConcurrency: navigator.hardwareConcurrency || null,
      deviceMemoryGb: navigator.deviceMemory || null,
      viewport: { width: innerWidth, height: innerHeight, dpr: devicePixelRatio },
      renderer,
      vendor,
      qaSettings: window.__eaglerAutotestSettings || null,
      workerPool: pool ? Object.fromEntries(Object.entries(pool).filter(([,v]) =>
        v === null || ['number', 'boolean', 'string'].includes(typeof v))) : null
    };
  });
}

async function runOneInContext(context, mode, repeat, variant, htmlPath) {
  const page = await context.newPage();
  const pageErrors = [];
  const gameLogs = [];
  page.on('pageerror', error => pageErrors.push(String(error.stack || error)));
  page.on('console', message => {
    const value = message.text();
    if (value.includes('[MeshWorkerPool]')) gameLogs.push(value);
  });
  const url = modeUrl(mode, baseUrlForHtml(htmlPath));
  await page.addInitScript(() => {
    window.__eaglerAutoTest = 'sp-inventory';
    window.__eaglerInventoryProbe = true;
    window.__eaglerPerfProbe = true;
    window.__eaglerInventoryState = null;
    window.__eaglerAutotestSettings = null;
  });
  console.log('[fps] START', JSON.stringify({ mode, repeat, url }));
  const startedAt = new Date().toISOString();
  const bootStartedAtMs = Date.now();
  await page.goto(url, { waitUntil: 'load', timeout: 180000 });
  await page.waitForFunction(
    () => window.__eaglerWorldReady === true && window.__eaglerTerrainReady === true,
    null, { timeout: 240000 }
  );
  const timeToWorldTerrainReadyMs = Date.now() - bootStartedAtMs;
  await wait(5000);

  const settings = await page.evaluate(() => window.__eaglerAutotestSettings || null);
  if (!settings || settings.renderDistance !== 8 || settings.seed !== '20261204') {
    throw new Error('Eight-chunk fixed-seed QA settings not applied: ' + JSON.stringify(settings));
  }

  await command(page, '/gamemode creative');
  await command(page, '/time set noon');
  await command(page, '/weather clear 1000000');
  await command(page, '/tp @s 0 80 0 0 0');
  const center = await page.evaluate(() => ({ x: innerWidth / 2, y: innerHeight / 2 }));
  await page.mouse.click(center.x, center.y, { button: 'left' }).catch(() => {});
  await startFrameProbe(page);
  await startWorkerTelemetry(page);

  // Identical warm-up before either measurement phase.
  await wait(WARMUP_MS);
  await page.evaluate(() => {
    window.__v37FrameSamples = [];
    window.__v37FrameLast = 0;
  });

  // Stationary camera phase.
  await wait(STATIONARY_MS);
  const stationaryFrames = await getFrameSamples(page);
  await page.evaluate(() => {
    window.__v37FrameSamples = [];
    window.__v37FrameLast = 0;
  });

  // Repeatable creative-flight segment through surface terrain and previously unseen chunks.
  await page.keyboard.down('w');
  const segmentStart = Date.now();
  let turn = 0;
  while (Date.now() - segmentStart < MOVEMENT_MS) {
    await wait(Math.min(12000, MOVEMENT_MS - (Date.now() - segmentStart)));
    turn++;
    // The canvas remains focused; this repeatable pointer movement changes the view direction.
    const x = center.x + ((turn % 2) ? 120 : -120);
    await page.mouse.move(x, center.y, { steps: 8 });
  }
  await page.keyboard.up('w').catch(() => {});
  const movementFrames = await getFrameSamples(page);
  const workerSamples = await stopAndReadWorkerTelemetry(page);
  const workerTelemetry = summarizeWorkerTelemetry(workerSamples);

  const final = await getEnvironment(page);
  const pool = final.workerPool || {};
  let modeCheck = { confirmed: null, reason: 'No explicit mode assertion for this mode' };
  if (mode === 'meshworkers=1') {
    const confirmed = pool.initialWorkerTarget === 1 && pool.workerCeiling === 1;
    modeCheck = { confirmed, reason: 'Expected initialWorkerTarget=1 and workerCeiling=1',
      initialWorkerTarget: pool.initialWorkerTarget, workerCeiling: pool.workerCeiling };
  } else if (mode === 'meshworkers=2') {
    const confirmed = pool.initialWorkerTarget === 2 && pool.workerCeiling === 2;
    modeCheck = { confirmed, reason: 'Expected initialWorkerTarget=2 and workerCeiling=2',
      initialWorkerTarget: pool.initialWorkerTarget, workerCeiling: pool.workerCeiling };
  } else if (mode === 'adaptive') {
    const confirmed = pool.adaptiveWorkers === true && pool.initialWorkerTarget === 1;
    modeCheck = { confirmed, reason: 'Expected adaptiveWorkers=true and initialWorkerTarget=1',
      adaptiveWorkers: pool.adaptiveWorkers, initialWorkerTarget: pool.initialWorkerTarget };
  } else if (mode === 'nomesh') {
    modeCheck = { confirmed: null, reason: 'Record disabled/worker counters and worker startup logs',
      disabled: pool.disabled, workers: pool.workers, ready: pool.ready };
  }
  const report = {
    variant,
    mode,
    modeCheck,
    repeat,
    startedAt,
    endedAt: new Date().toISOString(),
    durationsMs: { warmup: WARMUP_MS, stationary: STATIONARY_MS, movement: MOVEMENT_MS },
    settings,
    seed: settings.seed,
    renderDistance: settings.renderDistance,
    simulationDistance: settings.simulationDistance,
    timeToWorldTerrainReadyMs,
    stationary: summarize(stationaryFrames),
    movement: summarize(movementFrames),
    environment: final,
    userAgent: final.userAgent,
    hardwareConcurrency: final.hardwareConcurrency,
    deviceMemoryGb: final.deviceMemoryGb,
    webglRenderer: final.renderer,
    workerTelemetry,
    peakPendingGpuUploadBytes: workerTelemetry.peakPendingGpuUploadBytes,
    meanGpuUploadCpuMs: workerTelemetry.meanGpuUploadCpuMs,
    p95GpuUploadCpuMs: workerTelemetry.p95GpuUploadCpuMs,
    peakGpuUploadBytesPerSample: workerTelemetry.peakGpuUploadBytesPerSample,
    forcedGpuUploadDrainDelta: workerTelemetry.forcedGpuUploadDrainDelta,
    peakUsedHeapBytes: workerTelemetry.peakUsedHeapBytes,
    workerModeConfirmed: modeCheck.confirmed,
    pageErrors: pageErrors.length,
    pageErrorDetails: pageErrors,
    workerLogs: gameLogs
  };
  console.log('[fps] RESULT', JSON.stringify({
    variant, mode, repeat, modeCheck, stationary: report.stationary, movement: report.movement,
    workers: final.workerPool, errors: pageErrors.length
  }));
  return report;
}

async function runOne(browser, mode, repeat, variant, htmlPath) {
  const context = await browser.newContext({
    viewport: { width: VIEWPORT_WIDTH, height: VIEWPORT_HEIGHT },
    deviceScaleFactor: DEVICE_SCALE_FACTOR
  });
  try {
    return await runOneInContext(context, mode, repeat, variant, htmlPath);
  } finally {
    await context.close().catch(() => {});
  }
}

async function main() {
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.mkdirSync(path.dirname(CSV_OUT), { recursive: true });
  const browserArgs = HEADLESS
    ? ['--no-sandbox', '--enable-webgl', '--ignore-gpu-blocklist',
      '--enable-unsafe-swiftshader', '--use-gl=angle', '--use-angle=swiftshader']
    : (process.env.V37_BENCH_ARGS ? process.env.V37_BENCH_ARGS.split(/\s+/).filter(Boolean) : []);
  const browser = await chromium.launch({
    headless: HEADLESS,
    args: browserArgs
  });
  const browserVersion = browser.version();
  const modes = ['nomesh', 'meshworkers=1', 'meshworkers=2', 'adaptive'];
  const variants = pairedVariants
    ? [{ name: 'v37-baseline', html: baselineHtml }, { name: 'v38-optimized', html: optimizedHtml }]
    : [{ name: 'single', html: singleHtml }];
  const runs = [];
  const save = () => {
    const pairedComparisons = pairedVariants ? buildPairedComparisons(runs, modes, REPEATS, MIN_PHASE_FRAME_SAMPLES) : [];
    fs.writeFileSync(OUT, JSON.stringify({
    title: pairedVariants ? 'V37 versus V38 eight-chunk mesh-worker A/B' : 'V37 eight-chunk mesh-worker A/B',
    generatedAt: new Date().toISOString(),
    browserVersion,
    configuration: { warmupMs: WARMUP_MS, stationaryMs: STATIONARY_MS, movementMs: MOVEMENT_MS,
      repeats: REPEATS, minFrameSamples: MIN_PHASE_FRAME_SAMPLES,
       maxValidFrameMs: MAX_VALID_FRAME_MS,
       headless: HEADLESS, viewportWidth: VIEWPORT_WIDTH,
      viewportHeight: VIEWPORT_HEIGHT, deviceScaleFactor: DEVICE_SCALE_FACTOR,
      rendererMode: HEADLESS ? 'SwiftShader/software' : 'headed/browser-default-GPU',
      pairedComparison: pairedVariants,
      variants: variants.map(variant => ({ name: variant.name, html: path.basename(variant.html) })) },
    disclaimer: HEADLESS
      ? 'Headless Chromium uses SwiftShader/software rendering; results compare these builds on this runner only and are not target-GPU FPS claims.'
      : 'Headed Chromium uses the browser default GPU path; record this device/browser/GPU environment with the output.',
    comparisonMethod: pairedVariants
      ? 'Both builds use the same browser process, fixed seed, viewport, warm-up and capture windows. Baseline/optimized order alternates within each repeat and worker mode.'
      : 'Single-build worker-mode comparison.',
    runs,
    pairedComparisons,
    pairedComparisonInterpretation: 'Positive percentage values indicate improvement in V38: FPS and 1% lows rise; frame times, upload CPU, pending bytes and heap fall.'
    }, null, 2));
    fs.writeFileSync(CSV_OUT, toCsv(runs));
    if (pairedVariants) fs.writeFileSync(PAIRED_CSV_OUT, toPairedCsv(pairedComparisons));
  };

  // Write after every variant/mode so a later launch or terrain timeout cannot erase completed measurements.
  save();
  for (let repeat = 0; repeat < REPEATS; repeat++) {
    // Rotate worker-mode order between repeats to reduce warm-cache and run-order bias.
    const order = modes.map((_, i) => modes[(i + repeat) % modes.length]);
    for (let modeIndex = 0; modeIndex < order.length; modeIndex++) {
      const mode = order[modeIndex];
      // Alternate baseline/optimized first for each fixed worker mode across repeats.
      // Use the mode's stable index, not its rotated position in this repeat's order.
      const stableModeIndex = modes.indexOf(mode);
      const variantOrder = pairedVariants && ((repeat + stableModeIndex) % 2 === 1)
        ? variants.slice().reverse() : variants;
      for (const variant of variantOrder) {
        try {
          runs.push(await runOne(browser, mode, repeat + 1, variant.name, variant.html));
        } catch (error) {
          const failed = {
            variant: variant.name,
            mode,
            repeat: repeat + 1,
            failed: true,
            error: String(error.stack || error),
            endedAt: new Date().toISOString()
          };
          runs.push(failed);
          console.error('[fps] RUN FAILED', JSON.stringify(failed));
        }
        save();
      }
    }
  }
  await browser.close();
  const failures = runs.filter(run => run.failed ||
    (run.modeCheck && run.modeCheck.confirmed === false));
  const incompletePairs = pairedVariants
    ? buildPairedComparisons(runs, modes, REPEATS, MIN_PHASE_FRAME_SAMPLES).filter(pair => !pair.complete)
    : [];
  console.log('[fps] COMPLETE', OUT, CSV_OUT, 'runs=' + runs.length,
    'paired=' + pairedVariants, 'failed-or-unconfirmed=' + failures.length,
    'incomplete-pairs=' + incompletePairs.length, 'min-frame-samples=' + MIN_PHASE_FRAME_SAMPLES);
  if (failures.length || incompletePairs.length) process.exitCode = 1;
}
main().catch(error => {
  console.error('[fps] FAIL', error.stack || error);
  process.exit(1);
});
