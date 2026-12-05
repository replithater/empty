import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright';

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const results = [];
const screenshotsDir = 'gameplay-results';
let activePage = null;

function assert(condition, message, data = undefined) {
  const row = { name: message, pass: !!condition };
  if (data !== undefined) row.data = data;
  results.push(row);
  console.log((condition ? '[PASS] ' : '[FAIL] ') + message, data === undefined ? '' : JSON.stringify(data));
  if (!condition) throw new Error(message + (data === undefined ? '' : ': ' + JSON.stringify(data)));
}

async function readState(page) {
  return page.evaluate(() => window.__eaglerInventoryState || null);
}

async function waitForProbe(page, predicate, label, timeoutMs = 15000) {
  const start = Date.now();
  let last = null;
  while (Date.now() - start < timeoutMs) {
    last = await readState(page);
    if (last && predicate(last)) return last;
    await sleep(200);
  }
  throw new Error('Timed out waiting for ' + label + '; last probe=' + JSON.stringify(last));
}

async function canvasMetrics(page) {
  return page.evaluate(() => {
    const root = document.getElementById('game_frame');
    const canvas = root && [...root.querySelectorAll('canvas')]
      .sort((a, b) => (b.width * b.height) - (a.width * a.height))[0];
    if (!canvas) throw new Error('No game canvas in #game_frame');
    const rect = canvas.getBoundingClientRect();
    return {
      left: rect.left, top: rect.top, width: rect.width, height: rect.height,
      backingWidth: canvas.width, backingHeight: canvas.height
    };
  });
}

async function guiPoint(page, state, x, y) {
  const metrics = await canvasMetrics(page);
  return {
    x: metrics.left + x * metrics.width / state.screenWidth,
    y: metrics.top + y * metrics.height / state.screenHeight
  };
}

async function clickAtGui(page, state, x, y, button = 'left', modifiers = []) {
  const p = await guiPoint(page, state, x, y);
  await page.mouse.click(p.x, p.y, { button, modifiers });
}

async function slot(page, index, button = 'left', modifiers = []) {
  if (!Number.isInteger(index)) {
    throw new Error('slot() requires an integer menu-slot index; received ' + String(index) + '\\\\n' + new Error('slot caller').stack);
  }
  const state = await waitForProbe(page, s => s.slots && s.slots.some(v => v.index === index), 'menu slot ' + index);
  const entry = state.slots.find(v => v.index === index);
  if (!entry || !entry.active) throw new Error('Slot ' + index + ' is not active');
  await clickAtGui(page, state, entry.x, entry.y, button, modifiers);
  return entry;
}

async function moveToSlot(page, index) {
  if (!Number.isInteger(index)) {
    throw new Error('moveToSlot() requires an integer menu-slot index; received ' + String(index) + '\\\\n' + new Error('moveToSlot caller').stack);
  }
  const state = await waitForProbe(page, s => s.slots && s.slots.some(v => v.index === index), 'menu slot ' + index);
  const entry = state.slots.find(v => v.index === index);
  const p = await guiPoint(page, state, entry.x, entry.y);
  await page.mouse.move(p.x, p.y);
}

async function dragAcrossSlots(page, startIndex, targetIndices, button = 'left') {
  if (!Number.isInteger(startIndex) || !Array.isArray(targetIndices) || targetIndices.some(i => !Number.isInteger(i))) {
    throw new Error('dragAcrossSlots() requires integer menu-slot indices; start=' + String(startIndex) + ', targets=' + JSON.stringify(targetIndices));
  }
  const initial = await waitForProbe(page, s => s.slots && s.slots.some(v => v.index === startIndex), 'drag start slot');
  const startSlot = initial.slots.find(v => v.index === startIndex);
  let p = await guiPoint(page, initial, startSlot.x, startSlot.y);
  await page.mouse.move(p.x, p.y);
  await page.mouse.down({ button });

  for (const index of targetIndices) {
    const current = await waitForProbe(page, s => s.slots && s.slots.some(v => v.index === index), 'drag target ' + index);
    const target = current.slots.find(v => v.index === index);
    p = await guiPoint(page, current, target.x, target.y);
    await page.mouse.move(p.x, p.y, { steps: 4 });
    await sleep(120);
  }

  await page.mouse.up({ button });
  await sleep(600);
}

async function focusGame(page) {
  const metrics = await canvasMetrics(page);
  await page.mouse.click(metrics.left + metrics.width / 2, metrics.top + metrics.height / 2);
  await sleep(180);
  return await page.evaluate(() => ({
    activeElement: document.activeElement?.tagName || null,
    pointerLocked: !!document.pointerLockElement,
    canvasFocused: document.activeElement?.tagName === 'CANVAS'
  }));
}

async function command(page, value) {
  await focusGame(page);
  await page.keyboard.press('t');
  await page.keyboard.type(value, { delay: 1 });
  await page.keyboard.press('Enter');
  await sleep(700);
}

async function ensureInventory(page) {
  let state = await readState(page);
  if (state && state.menu === 'InventoryMenu') return state;
  await focusGame(page);
  await page.keyboard.press('e');
  return await waitForProbe(page, s => s.menu === 'InventoryMenu', 'player inventory screen', 12000);
}

async function closeMenu(page) {
  const state = await readState(page);
  if (state && state.menu) {
    await page.keyboard.press('Escape');
    await sleep(350);
    await page.evaluate(() => { window.__eaglerInventoryState = null; });
  }
}

function findSlot(state, itemId, min = 0, max = 999) {
  return state.slots.find(s => s.index >= min && s.index <= max && s.active && s.id === itemId && s.count > 0) || null;
}

function findEmptySlot(state, min = 9, max = 35, exclude = []) {
  return state.slots.find(s => s.index >= min && s.index <= max && s.active &&
    s.count === 0 && !exclude.includes(s.index)) || null;
}

function itemTotal(state, itemId) {
  const slots = state.slots
    .filter(s => s.id === itemId)
    .reduce((sum, s) => sum + s.count, 0);
  const carried = state.carried && state.carried.id === itemId ? state.carried.count : 0;
  return slots + carried;
}

async function waitItemState(page, itemId, expectedTotal, extraPredicate = () => true, label = itemId) {
  const start = Date.now();
  let last = null;
  while (Date.now() - start < 12000) {
    last = await readState(page);
    if (last && last.menu && itemTotal(last, itemId) === expectedTotal && extraPredicate(last)) return last;
    await sleep(180);
  }
  throw new Error('Timed out waiting for ' + label + '; expected total=' + expectedTotal +
    '; last state=' + JSON.stringify(last));
}

async function placeInHotbar(page, itemId, hotbarIndex = 36) {
  let state = await ensureInventory(page);
  const source = findSlot(state, itemId, 9, 45);
  if (!source) throw new Error('Could not find ' + itemId + ' to move to hotbar');
  const target = state.slots.find(s => s.index === hotbarIndex && s.active);
  if (!target) throw new Error('Hotbar slot ' + hotbarIndex + ' is missing');
  await slot(page, source.index, 'left');
  state = await waitForProbe(page, s => s.carried && s.carried.count > 0, 'pick up ' + itemId);
  await slot(page, hotbarIndex, 'left');
  state = await waitForProbe(page, s => s.carried.count === 0 &&
    s.slots.some(x => x.index === hotbarIndex && x.id === itemId), 'put ' + itemId + ' in hotbar');
  return state;
}

async function run() {
  fs.mkdirSync(screenshotsDir, { recursive: true });
  const browser = await chromium.launch({
    headless: true,
    args: [
      '--no-sandbox',
      '--enable-webgl',
      '--ignore-gpu-blocklist',
      '--enable-unsafe-swiftshader',
      '--use-gl=angle',
      '--use-angle=swiftshader'
    ]
  });

  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1
  });
  activePage = page;

  const pageErrors = [];
  const consoleErrors = [];
  const requestFailures = [];
  page.on('pageerror', error => pageErrors.push(String(error.stack || error)));
  page.on('console', message => {
    if (message.type() === 'error') consoleErrors.push(message.text());
  });
  page.on('requestfailed', request => requestFailures.push({
    url: request.url(), error: request.failure()?.errorText || 'unknown'
  }));

  const html = process.env.V37_HTML;
  if (!html || !fs.existsSync(html)) throw new Error('V37_HTML must identify the built standalone HTML');
  const url = process.env.V37_URL || ('http://127.0.0.1:4173/' + path.basename(html));
  console.log('[gameplay] Chromium', browser.version());
  console.log('[gameplay] Loading normal generated Survival world with inventory probe enabled');
  await page.addInitScript(() => {
    window.__qaKeyEvents = [];
    document.addEventListener('keydown', event => {
      window.__qaKeyEvents.push({ key: event.key, code: event.code, at: performance.now() });
      if (window.__qaKeyEvents.length > 100) window.__qaKeyEvents.shift();
    }, true);
    window.__eaglerAutoTest = 'sp-inventory';
    window.__eaglerInventoryProbe = true;
    window.__eaglerPerfProbe = true;
    window.__eaglerInventoryState = null;
    window.__eaglerAutotestSettings = null;
    window.__eaglerBlockPlacementEvents = [];
    window.__eaglerLastBlockPlacement = null;
    window.__eaglerBlockBreakEvents = [];
    window.__eaglerLastBlockBreak = null;
  });
  await page.goto(url, { waitUntil: 'load', timeout: 180000 });
  await page.waitForFunction(
    () => window.__eaglerWorldReady === true && window.__eaglerTerrainReady === true,
    null, { timeout: 240000 }
  );
  await sleep(3000);
  assert(true, 'normal generated world joined and terrain became ready');

  const initialFocus = await focusGame(page);
  const survivalProbe = await page.evaluate((focus) => ({
    worldReady: window.__eaglerWorldReady === true,
    terrainReady: window.__eaglerTerrainReady === true,
    gameReady: window.__eaglerGameReady === true,
    settings: window.__eaglerAutotestSettings,
    initialFocus: focus,
    pointerLocked: !!document.pointerLockElement,
    activeElement: document.activeElement?.tagName || null,
    keyEvents: window.__qaKeyEvents
  }), initialFocus);
  assert(survivalProbe.settings && survivalProbe.settings.renderDistance === 8,
    'QA world is explicitly set to eight render-distance chunks', survivalProbe.settings);
  assert(survivalProbe.settings.seed === '20261204',
    'QA world uses the fixed benchmark seed', survivalProbe.settings);
  fs.writeFileSync(path.join(screenshotsDir, 'initial-world.json'), JSON.stringify(survivalProbe, null, 2));

  // A. Right-click takes ceil(n/2); right-click into an empty slot inserts one.
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:cobblestone 64');
  let state = await ensureInventory(page);
  let source = findSlot(state, 'minecraft:cobblestone', 9, 45);
  if (!source) throw new Error('Cobblestone test stack was not granted');
  const halfTarget = findEmptySlot(state, 9, 35, [source.index]);
  if (!halfTarget) throw new Error('No empty player inventory slot for half-stack test');
  console.log('[gameplay] Selected cobblestone stack and half-stack target',
    JSON.stringify({ source, halfTarget, observedCobblestoneSlots: state.slots.filter(s =>
      s.id === 'minecraft:cobblestone').map(s => ({ index: s.index, count: s.count })) }));

  await slot(page, source.index, 'right');
  state = await waitItemState(page, 'minecraft:cobblestone', 64,
    s => s.carried.count === 32 && s.slots.find(x => x.index === source.index).count === 32,
    'right-click half pickup from 64');
  assert(true, 'right-click takes half of an even stack (64 -> 32 carried + 32 left)');

  await slot(page, halfTarget.index, 'right');
  state = await waitItemState(page, 'minecraft:cobblestone', 64,
    s => s.carried.count === 31 && s.slots.find(x => x.index === halfTarget.index).count === 1,
    'right-click places one item into empty slot');
  assert(true, 'right-click places exactly one item into an empty slot');

  await slot(page, halfTarget.index, 'left');
  state = await waitItemState(page, 'minecraft:cobblestone', 64,
    s => s.carried.count === 0 && s.slots.find(x => x.index === halfTarget.index).count === 32,
    'left-click merges carried stack');
  assert(true, 'left-click merges the rest of a stack into matching items without loss');
  assert(itemTotal(state, 'minecraft:cobblestone') === 64, 'even-stack operations conserve all 64 blocks');

  // B. Odd half-stack rounds upward (17 -> 9 carried + 8 remaining).
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:dirt 17');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:dirt', 9, 45);
  if (!source) throw new Error('Dirt test stack was not granted');
  const oddSourceIndex = source.index;
  const oddTarget = findEmptySlot(state, 9, 35, [oddSourceIndex]);
  if (!oddTarget) throw new Error('No empty slot for odd half-stack test');
  await slot(page, oddSourceIndex, 'right');
  state = await waitItemState(page, 'minecraft:dirt', 17,
    s => s.carried.count === 9 && s.slots.find(x => x.index === oddSourceIndex).count === 8,
    'odd half pickup rounds up');
  assert(true, 'right-click takes the rounded-up half of an odd stack (17 -> 9 + 8)');
  await slot(page, oddTarget.index, 'right');
  state = await waitItemState(page, 'minecraft:dirt', 17,
    s => s.carried.count === 8 && s.slots.find(x => x.index === oddTarget.index).count === 1,
    'odd stack place one');
  assert(true, 'right-click places one from the odd half-stack');
  assert(itemTotal(state, 'minecraft:dirt') === 17, 'odd half-stack operations conserve all 17 items');

  // C. Left-button drag evenly distributes; right-button drag puts one in each slot.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:oak_planks 9');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:oak_planks', 9, 45);
  if (!source) throw new Error('Planks stack was not granted');
  await slot(page, source.index, 'left');
  state = await waitItemState(page, 'minecraft:oak_planks', 9, s => s.carried.count === 9, 'pick up nine planks');
  const dragTargets = [15, 16];
  await dragAcrossSlots(page, 14, dragTargets, 'left');
  const evenSplitSlots = [14, ...dragTargets];
  state = await waitItemState(page, 'minecraft:oak_planks', 9,
    s => evenSplitSlots.every(i => s.slots.find(x => x.index === i).count === 3) && s.carried.count === 0,
    'left drag distributes evenly across three slots');
  assert(true, 'left-button drag splits a 9-stack evenly into three stacks of 3');
  assert(itemTotal(state, 'minecraft:oak_planks') === 9, 'even drag-split conserves all planks');

  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:sandstone 5');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:sandstone', 9, 45);
  if (!source) throw new Error('Sandstone stack was not granted');
  await slot(page, source.index, 'left');
  state = await waitItemState(page, 'minecraft:sandstone', 5, s => s.carried.count === 5, 'pick up five sandstone');
  const oneEachTargets = [20, 21];
  await dragAcrossSlots(page, 19, oneEachTargets, 'right');
  const oneEachSlots = [19, ...oneEachTargets];
  state = await waitItemState(page, 'minecraft:sandstone', 5,
    s => oneEachSlots.every(i => s.slots.find(x => x.index === i).count === 1) && s.carried.count === 2,
    'right drag inserts one into each slot');
  assert(true, 'right-button drag places one item in each of three selected slots');
  assert(itemTotal(state, 'minecraft:sandstone') === 5, 'one-each drag-split conserves all sandstone');

  // D. Shift-click quick-move must transfer between main inventory and hotbar.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:gravel 12');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:gravel', 9, 45);
  if (!source) throw new Error('Gravel stack was not granted');
  const shiftSourceIndex = source.index;
  const shiftDestinationRange = shiftSourceIndex >= 36 ? [9, 35] : [36, 44];
  await page.keyboard.down('Shift');
  await slot(page, source.index, 'left');
  await page.keyboard.up('Shift');
  state = await waitItemState(page, 'minecraft:gravel', 12,
    s => s.slots.some(x => x.index >= shiftDestinationRange[0] &&
      x.index <= shiftDestinationRange[1] && x.id === 'minecraft:gravel' && x.count === 12),
    'shift-click quick-moves stack between main inventory and hotbar');
  assert(true, 'Shift-click quick-moves a full stack between the main inventory and hotbar');

  const movedGravel = state.slots.find(x => x.index >= shiftDestinationRange[0] &&
    x.index <= shiftDestinationRange[1] && x.id === 'minecraft:gravel' && x.count === 12);
  const reverseRange = movedGravel.index >= 36 ? [9, 35] : [36, 44];
  await page.keyboard.down('Shift');
  await slot(page, movedGravel.index, 'left');
  await page.keyboard.up('Shift');
  state = await waitItemState(page, 'minecraft:gravel', 12,
    s => s.slots.some(x => x.index >= reverseRange[0] &&
      x.index <= reverseRange[1] && x.id === 'minecraft:gravel' && x.count === 12),
    'shift-click moves stack back across inventory regions');
  assert(true, 'Shift-click quick-moves the same stack back to its original inventory region');

  // E. Double-click first merges one stack, then PICKUP_ALL gathers remaining matching stacks.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:torch 64');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:torch', 9, 45);
  if (!source || source.count !== 64) throw new Error('Torch stack for pickup-all test was not granted');
  const firstTorchSlot = source.index;
  const secondTorchSlot = findEmptySlot(state, 9, 35, [firstTorchSlot]);
  if (!secondTorchSlot) throw new Error('No empty slot for the second torch stack');

  // Make a 32-stack and divide the other 32 across three slots (10/11 each).
  await slot(page, firstTorchSlot, 'right');
  state = await waitItemState(page, 'minecraft:torch', 64,
    s => s.carried.count === 32 && s.slots.find(x => x.index === firstTorchSlot).count === 32,
    'pickup half of 64 torches');
  await slot(page, secondTorchSlot.index, 'left');
  state = await waitItemState(page, 'minecraft:torch', 64,
    s => s.carried.count === 0 && s.slots.find(x => x.index === secondTorchSlot.index).count === 32,
    'place first half into a separate slot');
  await slot(page, secondTorchSlot.index, 'left');
  state = await waitItemState(page, 'minecraft:torch', 64,
    s => s.carried.count === 32 && s.slots.find(x => x.index === secondTorchSlot.index).count === 0,
    'pick up second half to split across three slots');
  const splitSlotB = findEmptySlot(state, 9, 35, [firstTorchSlot, secondTorchSlot.index]);
  if (!splitSlotB) throw new Error('No second empty slot for pickup-all fixture');
  const splitSlotC = findEmptySlot(state, 9, 35, [firstTorchSlot, secondTorchSlot.index, splitSlotB.index]);
  if (!splitSlotC) throw new Error('No third empty slot for pickup-all fixture');
  const splitSlots = [secondTorchSlot.index, splitSlotB.index, splitSlotC.index];
  await dragAcrossSlots(page, splitSlots[0], splitSlots.slice(1), 'left');
  state = await waitItemState(page, 'minecraft:torch', 64,
    s => splitSlots.every(i => s.slots.find(x => x.index === i).count > 0) && s.carried.count === 0,
    'split 32 torches across three matching slots');
  assert(true, 'left drag creates three matching stacks for double-click pickup-all');
  assert(itemTotal(state, 'minecraft:torch') === 64, 'pickup-all fixture conserves every torch');

  // Pick up the isolated 32-stack. First click on splitSlots[0] merges that stack;
  // the second click must then gather the two remaining matching stacks.
  await slot(page, firstTorchSlot, 'left');
  state = await waitForProbe(page, s => s.carried.id === 'minecraft:torch' && s.carried.count === 32,
    'pick up isolated 32 torch stack before pickup-all');
  const allPoint = await guiPoint(page, state,
    state.slots.find(x => x.index === splitSlots[0]).x,
    state.slots.find(x => x.index === splitSlots[0]).y);
  await page.mouse.dblclick(allPoint.x, allPoint.y, { button: 'left', delay: 60 });
  state = await waitItemState(page, 'minecraft:torch', 64,
    s => s.carried.count === 64 &&
      s.slots.find(x => x.index === firstTorchSlot).count === 0 &&
      splitSlots.every(i => s.slots.find(x => x.index === i).count === 0),
    'double-click pickup-all gathers all remaining matching stacks');
  assert(true, 'double-click PICKUP_ALL gathers the other two stacks after the first stack merges');
  assert(itemTotal(state, 'minecraft:torch') === 64, 'double-click pickup-all conserves all 64 torches');

  // F. Number-key swaps exchange a hotbar slot with the hovered inventory slot.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:apple 1');
  await command(page, '/give @s minecraft:stone 1');
  await command(page, '/give @s minecraft:dirt 1');
  state = await ensureInventory(page);
  let appleSource = findSlot(state, 'minecraft:apple', 9, 44);
  let stoneSource = findSlot(state, 'minecraft:stone', 9, 44);
  let dirtSource = findSlot(state, 'minecraft:dirt', 9, 44);
  if (!appleSource || !stoneSource || !dirtSource) throw new Error('Apple, stone, and dirt are required for the hotbar swap test');

  // Put a distinct apple in hotbar slot 1 and move the swap candidates to main inventory.
  if (appleSource.index !== 36) {
    await slot(page, appleSource.index, 'left');
    await slot(page, 36, 'left');
    state = await waitForProbe(page, s => s.carried.count === 0 &&
      s.slots.find(x => x.index === 36).id === 'minecraft:apple',
      'place apple into hotbar slot one');
  }
  stoneSource = findSlot(state, 'minecraft:stone', 9, 44);
  dirtSource = findSlot(state, 'minecraft:dirt', 9, 44);
  if (!stoneSource || !dirtSource) throw new Error('Stone and dirt disappeared while preparing hotbar swap test');
  const stoneMainTarget = findEmptySlot(state, 9, 35, [stoneSource.index, dirtSource.index]);
  if (!stoneMainTarget) throw new Error('No empty main-inventory slot for stone');
  await slot(page, stoneSource.index, 'left');
  await slot(page, stoneMainTarget.index, 'left');
  state = await waitForProbe(page, s => s.carried.count === 0 &&
    s.slots.find(x => x.index === stoneMainTarget.index).id === 'minecraft:stone',
    'move stone into main inventory');
  dirtSource = findSlot(state, 'minecraft:dirt', 9, 44);
  if (!dirtSource) throw new Error('Dirt source disappeared before moving into the main inventory');
  const dirtMainTarget = findEmptySlot(state, 9, 35, [stoneMainTarget.index, dirtSource.index]);
  if (!dirtMainTarget) throw new Error('No empty main-inventory slot for dirt');
  await slot(page, dirtSource.index, 'left');
  await slot(page, dirtMainTarget.index, 'left');
  state = await waitForProbe(page, s => s.carried.count === 0 &&
    s.slots.find(x => x.index === dirtMainTarget.index).id === 'minecraft:dirt',
    'move dirt into main inventory');

  await moveToSlot(page, stoneMainTarget.index);
  await page.keyboard.press('1');
  state = await waitForProbe(page, s => s.slots.find(x => x.index === 36).id === 'minecraft:stone' &&
    s.slots.find(x => x.index === stoneMainTarget.index).id === 'minecraft:apple',
    'number-key swaps stone with apple in hotbar slot one');
  assert(true, 'number-key 1 swaps a hovered inventory item with the hotbar item');
  await moveToSlot(page, dirtMainTarget.index);
  await page.keyboard.press('1');
  state = await waitForProbe(page, s => s.slots.find(x => x.index === 36).id === 'minecraft:dirt' &&
    s.slots.find(x => x.index === dirtMainTarget.index).id === 'minecraft:stone',
    'number-key swaps dirt with the current hotbar item');
  assert(true, 'a second number-key swap returns the prior hotbar item to the hovered slot');
  assert(itemTotal(state, 'minecraft:stone') === 1 && itemTotal(state, 'minecraft:dirt') === 1 &&
    itemTotal(state, 'minecraft:apple') === 1,
    'number-key hotbar swaps conserve all three item stacks');

  // G. Two-by-two player crafting: four planks -> one crafting table; take output by click.

  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:oak_planks 4');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:oak_planks', 9, 45);
  if (!source) throw new Error('2x2 recipe planks were not granted');
  await slot(page, source.index, 'left');
  for (const index of [1, 2, 3, 4]) {
    await slot(page, index, 'right');
  }
  state = await waitForProbe(page, s => s.menu === 'InventoryMenu' &&
    s.slots.find(x => x.index === 0).id === 'minecraft:crafting_table' &&
    s.slots.find(x => x.index === 0).count === 1,
    '2x2 crafting table recipe result');
  assert(true, '2x2 inventory recipe recognizes four planks as a crafting table');
  await slot(page, 0, 'left');
  state = await waitItemState(page, 'minecraft:crafting_table', 1,
    s => s.carried.id === 'minecraft:crafting_table' && s.carried.count === 1 &&
      [1, 2, 3, 4].every(i => s.slots.find(x => x.index === i).count === 0),
    'take 2x2 crafting result');
  assert(true, 'left-click takes the crafting result and consumes its four ingredients');
  assert(itemTotal(state, 'minecraft:oak_planks') === 0, '2x2 recipe consumes all four planks');
  await slot(page, 36, 'left');
  state = await waitForProbe(page, s => s.carried.count === 0 &&
    s.slots.find(x => x.index === 36).id === 'minecraft:crafting_table',
    'move crafting table into hotbar');
  assert(true, 'crafted block can be moved into a hotbar slot');

  // H. Place the crafted block into real generated terrain and require a server-side placement receipt.
  await closeMenu(page);
  await command(page, '/setblock ~ ~ ~3 minecraft:stone');
  await command(page, '/tp @s ~ ~ ~ 0 20');
  await page.keyboard.press('1');
  await sleep(300);
  const beforePlacementCount = await page.evaluate(() => (window.__eaglerBlockPlacementEvents || []).length);
  const metrics = await canvasMetrics(page);
  await page.mouse.click(metrics.left + metrics.width / 2, metrics.top + metrics.height / 2, { button: 'right' });
  await page.waitForFunction(
    before => (window.__eaglerBlockPlacementEvents || []).length > before &&
      window.__eaglerLastBlockPlacement?.blockId === 'minecraft:crafting_table',
    beforePlacementCount, { timeout: 12000 }
  );
  let placeEvent = await page.evaluate(() => window.__eaglerLastBlockPlacement);
  assert(placeEvent.remainingItemCount === 0, 'placing the single crafted table decrements the stack from 1 to 0', placeEvent);
  assert(placeEvent.blockId === 'minecraft:crafting_table', 'integrated server confirms a crafting table was placed', placeEvent);

  // I. Use a placed crafting table; craft a chest in the real 3x3 menu and shift-click its result.
  await command(page, '/give @s minecraft:oak_planks 8');
  await page.mouse.click(metrics.left + metrics.width / 2, metrics.top + metrics.height / 2, { button: 'right' });
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu', 'placed crafting table opens 3x3 crafting menu', 12000);
  assert(true, 'placed crafting table opens the real 3x3 CraftingMenu');

  source = findSlot(state, 'minecraft:oak_planks', 10, 45);
  if (!source || source.count !== 8) throw new Error('Eight planks not present in crafting-table menu inventory');
  await slot(page, source.index, 'left');
  for (const index of [1, 2, 3, 4, 6, 7, 8, 9]) {
    await slot(page, index, 'right');
  }
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu' &&
    s.slots.find(x => x.index === 0).id === 'minecraft:chest' &&
    s.slots.find(x => x.index === 0).count === 1,
    '3x3 chest recipe result');
  assert(true, '3x3 crafting grid recognizes the eight-plank chest recipe');
  await page.keyboard.down('Shift');
  await slot(page, 0, 'left');
  await page.keyboard.up('Shift');
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu' &&
    s.slots.find(x => x.index === 0).count === 0 &&
    itemTotal(s, 'minecraft:chest') === 1 &&
    [1, 2, 3, 4, 6, 7, 8, 9].every(i => s.slots.find(x => x.index === i).count === 0),
    'shift-click collects crafted chest and consumes grid');
  assert(true, 'Shift-click collects the crafting output into inventory and consumes all eight ingredients');
  assert(itemTotal(state, 'minecraft:oak_planks') === 0, '3x3 chest recipe consumes all eight planks');

  // J. Furnace recipe tests a second full 3x3 pattern and result path.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:cobblestone 8');
  await page.mouse.click(metrics.left + metrics.width / 2, metrics.top + metrics.height / 2, { button: 'right' });
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu', 'reopen crafting table for furnace recipe');
  source = findSlot(state, 'minecraft:cobblestone', 10, 45);
  if (!source || source.count !== 8) throw new Error('Eight cobblestone not present for furnace recipe');
  await slot(page, source.index, 'left');
  for (const index of [1, 2, 3, 4, 6, 7, 8, 9]) {
    await slot(page, index, 'right');
  }
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu' &&
    s.slots.find(x => x.index === 0).id === 'minecraft:furnace',
    'furnace recipe result');
  assert(true, '3x3 ring recipe recognizes eight cobblestone as a furnace');
  await slot(page, 0, 'left');
  state = await waitForProbe(page, s => s.menu === 'CraftingMenu' &&
    itemTotal(s, 'minecraft:furnace') === 1 &&
    [1, 2, 3, 4, 6, 7, 8, 9].every(i => s.slots.find(x => x.index === i).count === 0),
    'collect furnace result and consume cobblestone');
  assert(true, 'crafting result click collects the furnace and consumes all eight cobblestone');

  // K. Place exactly one block from an eight-block stack; server receipt must show seven remain.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:oak_planks 8');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:oak_planks', 9, 45);
  if (!source) throw new Error('Eight oak planks not granted for block placement test');
  if (source.index !== 36) {
    const hotbarOne = state.slots.find(x => x.index === 36);
    if (!hotbarOne || hotbarOne.count !== 0) throw new Error('Hotbar slot one must be empty after /clear');
    await slot(page, source.index, 'left');
    await slot(page, 36, 'left');
  }
  state = await waitForProbe(page, s => s.carried.count === 0 &&
    s.slots.find(x => x.index === 36).id === 'minecraft:oak_planks' &&
    s.slots.find(x => x.index === 36).count === 8,
    'move eight planks into hotbar slot one');
  await closeMenu(page);
  await command(page, '/setblock ~ ~ ~-3 minecraft:stone');
  await command(page, '/tp @s ~ ~ ~ 180 20');
  await page.keyboard.press('1');
  await sleep(300);
  const beforePlankPlacement = await page.evaluate(() => (window.__eaglerBlockPlacementEvents || []).length);
  const metrics2 = await canvasMetrics(page);
  await page.mouse.click(metrics2.left + metrics2.width / 2, metrics2.top + metrics2.height / 2, { button: 'right' });
  await page.waitForFunction(
    before => (window.__eaglerBlockPlacementEvents || []).length > before &&
      window.__eaglerLastBlockPlacement?.blockId === 'minecraft:oak_planks',
    beforePlankPlacement, { timeout: 12000 }
  );
  placeEvent = await page.evaluate(() => window.__eaglerLastBlockPlacement);
  assert(placeEvent.remainingItemCount === 7,
    'right-click places exactly one oak plank from a stack of eight (8 -> 7)', placeEvent);

  // L. Survival mining: server confirms a stone break and the correct tool yields a cobblestone drop.
  await closeMenu(page);
  await command(page, '/clear @s');
  await command(page, '/give @s minecraft:wooden_pickaxe 1');
  state = await ensureInventory(page);
  source = findSlot(state, 'minecraft:wooden_pickaxe', 9, 45);
  if (!source) throw new Error('Wooden pickaxe was not granted for mining test');
  if (source.index !== 36) {
    const hotbarOne = state.slots.find(x => x.index === 36);
    if (!hotbarOne || hotbarOne.count !== 0) throw new Error('Hotbar slot one must be empty for mining test');
    await slot(page, source.index, 'left');
    await slot(page, 36, 'left');
    state = await waitForProbe(page, s => s.carried.count === 0 &&
      s.slots.find(x => x.index === 36).id === 'minecraft:wooden_pickaxe',
      'move wooden pickaxe into hotbar slot one');
  }
  await closeMenu(page);
  await command(page, '/gamemode survival');
  await command(page, '/setblock ~ ~ ~3 minecraft:stone');
  await command(page, '/tp @s ~ ~ ~ 0 20');
  await page.keyboard.press('1');
  await sleep(400);
  const beforeBlockBreak = await page.evaluate(() => (window.__eaglerBlockBreakEvents || []).length);
  const miningCanvas = await canvasMetrics(page);
  const miningPoint = {
    x: miningCanvas.left + miningCanvas.width / 2,
    y: miningCanvas.top + miningCanvas.height / 2
  };
  await page.mouse.move(miningPoint.x, miningPoint.y);
  await page.mouse.down({ button: 'left' });
  await sleep(5000);
  await page.mouse.up({ button: 'left' });
  await page.waitForFunction(
    before => (window.__eaglerBlockBreakEvents || []).length > before &&
      window.__eaglerLastBlockBreak?.blockId === 'minecraft:stone',
    beforeBlockBreak, { timeout: 15000 }
  );
  const breakEvent = await page.evaluate(() => window.__eaglerLastBlockBreak);
  assert(breakEvent.blockId === 'minecraft:stone',
    'integrated server confirms the Survival stone block was broken', breakEvent);
  assert(Number.isInteger(breakEvent.x) && Number.isInteger(breakEvent.y) && Number.isInteger(breakEvent.z),
    'server break receipt contains exact block coordinates', breakEvent);

  // Move into pickup range of the dropped item, then assert the drop entered player inventory.
  await page.keyboard.down('w');
  await sleep(700);
  await page.keyboard.up('w');
  await sleep(1800);
  state = await ensureInventory(page);
  const minedCobblestone = findSlot(state, 'minecraft:cobblestone', 9, 45);
  assert(!!minedCobblestone && minedCobblestone.count >= 1,
    'mining stone with a wooden pickaxe produces and collects a cobblestone drop',
    minedCobblestone || state.slots.filter(x => x.index >= 9 && x.index <= 45));

  // Final diagnostics and invariants.
  const finalState = await page.evaluate(() => ({
    worldReady: window.__eaglerWorldReady === true,
    terrainReady: window.__eaglerTerrainReady === true,
    inventoryProbe: window.__eaglerInventoryState,
    blockPlacementEvents: window.__eaglerBlockPlacementEvents || [],
    blockBreakEvents: window.__eaglerBlockBreakEvents || [],
    pageErrors: window.__gameplayPageErrors || []
  }));
  assert(finalState.worldReady && finalState.terrainReady, 'world remains loaded after inventory and crafting tests');
  assert(pageErrors.length === 0, 'no uncaught JavaScript page errors', pageErrors);
  fs.writeFileSync(path.join(screenshotsDir, 'gameplay-inventory-report.json'), JSON.stringify({
    browser: browser.version(),
    url,
    createdAt: new Date().toISOString(),
    results,
    pageErrors,
    consoleErrors,
    requestFailures,
    finalState
  }, null, 2));
  await page.screenshot({ path: path.join(screenshotsDir, 'gameplay-final-screen.png'), timeout: 10000 }).catch(() => {});
  await browser.close();

  console.log('[gameplay] PASS all ' + results.length + ' inventory, crafting, and placement assertions');
}

run().catch(async error => {
  console.error('[gameplay] FAIL', error.stack || error);
  try {
    fs.mkdirSync(screenshotsDir, { recursive: true });
    fs.writeFileSync(path.join(screenshotsDir, 'gameplay-failure.json'), JSON.stringify({
      error: String(error.stack || error),
      results,
      at: new Date().toISOString()
    }, null, 2));
    if (activePage) {
      const diagnostic = await activePage.evaluate(() => ({
        activeElement: document.activeElement?.tagName || null,
        pointerLocked: !!document.pointerLockElement,
        keyEvents: window.__qaKeyEvents || [],
        inventoryState: window.__eaglerInventoryState || null,
        gameReady: window.__eaglerGameReady === true
      })).catch(e => ({ diagnosticError: String(e) }));
      fs.writeFileSync(path.join(screenshotsDir, 'gameplay-input-diagnostics.json'), JSON.stringify(diagnostic, null, 2));
      await activePage.screenshot({ path: path.join(screenshotsDir, 'gameplay-failure.png'), timeout: 10000 }).catch(() => {});
    }
  } catch (_) {}
  process.exit(1);
});
