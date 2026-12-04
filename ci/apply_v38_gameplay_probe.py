#!/usr/bin/env python3
"""Add test-only authoritative inventory and block-placement probes to the V37 browser client."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "handoff" / "V37-26.2-Handoff-20261202" / "SOURCE" / "project"


def read(rel: str) -> str:
    path = ROOT / rel
    if not path.is_file():
        raise SystemExit(f"required gameplay source missing: {rel}")
    return path.read_text()


def write(rel: str, value: str) -> None:
    (ROOT / rel).write_text(value)


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one source anchor, found {count}")
    return source.replace(old, new, 1)


# Common platform stub: test probes remain inert outside the TeaVM browser target.
common_rel = "platform/src/main/java/net/lax1dude/eaglercraft/v1_8/internal/PlatformBootSignal.java"
common = read(common_rel)
common = replace_once(
    common,
    '''\tpublic static boolean autoTestSp() {
\t\treturn false;
\t}''',
    '''\tpublic static boolean autoTestSp() {
\t\treturn false;
\t}

\t/** True only for the isolated browser inventory/gameplay QA session. */
\tpublic static boolean autoTestInventory() {
\t\treturn false;
\t}

\t/** Test-only snapshot of the open menu, its slots, and the carried stack. */
\tpublic static void reportInventoryProbe(final String json) {
\t}

\t/** Test-only confirmation emitted by the integrated server after a block is placed. */
\tpublic static void reportAutotestBlockPlacement(final String blockId, final int x, final int y,
\t\t\tfinal int z, final int remainingItemCount) {
\t}''',
    "common PlatformBootSignal autotest methods",
)
write(common_rel, common)


# TeaVM platform bridge: set the same auto-world path, but expose authoritative menu state.
web_rel = "platform-teavm/src/main/java/net/lax1dude/eaglercraft/v1_8/internal/PlatformBootSignal.java"
web = read(web_rel)
web = replace_once(
    web,
    "@JSBody(params = {}, script = \\"return globalThis.__eaglerAutoTest === 'sp';\\")",
    "@JSBody(params = {}, script = \\"return globalThis.__eaglerAutoTest === 'sp' || globalThis.__eaglerAutoTest === 'sp-inventory';\\")",
    "TeaVM singleplayer autotest mode",
)
web = replace_once(
    web,
    "\tpublic static native boolean autoTestSp();",
    '''\tpublic static native boolean autoTestSp();

\t@JSBody(params = {}, script = "return globalThis.__eaglerAutoTest === 'sp-inventory';")
\tpublic static native boolean autoTestInventory();

\t@JSBody(params = { "json" }, script = "try { if (globalThis.__eaglerInventoryProbe === true) { globalThis.__eaglerInventoryState = JSON.parse(json); } } catch(e) {}")
\tpublic static native void reportInventoryProbe(String json);

\t@JSBody(params = { "blockId", "x", "y", "z", "remainingItemCount" }, script = "try { if (globalThis.__eaglerInventoryProbe === true) { var event = { blockId: blockId, x: x, y: y, z: z, remainingItemCount: remainingItemCount, at: Date.now() }; globalThis.__eaglerLastBlockPlacement = event; if (!Array.isArray(globalThis.__eaglerBlockPlacementEvents)) globalThis.__eaglerBlockPlacementEvents = []; globalThis.__eaglerBlockPlacementEvents.push(event); if (globalThis.__eaglerBlockPlacementEvents.length > 100) globalThis.__eaglerBlockPlacementEvents.shift(); } } catch(e) {}")
\tpublic static native void reportAutotestBlockPlacement(String blockId, int x, int y, int z, int remainingItemCount);''',
    "TeaVM inventory and block-placement bridge methods",
)
write(web_rel, web)


# Keep the full test-world path: normal world generation, survival mode, but commands enabled
# for deterministic /give and /setblock setup.
create_rel = "game/src/main/java/net/minecraft/client/gui/screens/worldselection/CreateWorldScreen.java"
create = read(create_rel)
create = replace_once(
    create,
    '''      if (!autoTestCreated && net.lax1dude.eaglercraft.v1_8.internal.PlatformBootSignal.autoTestSp()) {
         autoTestCreated = true;
         this.onCreate();
      }''',
    '''      if (!autoTestCreated && net.lax1dude.eaglercraft.v1_8.internal.PlatformBootSignal.autoTestSp()) {
         autoTestCreated = true;
         if (net.lax1dude.eaglercraft.v1_8.internal.PlatformBootSignal.autoTestInventory()) {
            // Preserve the normal SURVIVAL world, but enable commands for deterministic item setup.
            this.uiState.setAllowCommands(true);
         }
         this.onCreate();
      }''',
    "normal-world inventory autotest creation hook",
)
write(create_rel, create)


# Publish live logical slot coordinates and exact stack counts from the real inventory screen.
screen_rel = "game/src/main/java/net/minecraft/client/gui/screens/inventory/AbstractContainerScreen.java"
screen = read(screen_rel)
screen = replace_once(
    screen,
    "import net.minecraft.core.component.DataComponents;",
    "import net.minecraft.core.component.DataComponents;\nimport net.minecraft.core.registries.BuiltInRegistries;",
    "inventory probe registry import",
)
screen = replace_once(
    screen,
    "import net.minecraft.client.renderer.RenderPipelines;",
    "import net.minecraft.client.renderer.RenderPipelines;\nimport net.lax1dude.eaglercraft.v1_8.internal.PlatformBootSignal;",
    "inventory probe platform import",
)
screen = replace_once(
    screen,
    '''      if (previouslyHoveredSlot != null && previouslyHoveredSlot != this.hoveredSlot) {
         this.onStopHovering(previouslyHoveredSlot);
      }

      graphics.pose().popMatrix();''',
    '''      if (previouslyHoveredSlot != null && previouslyHoveredSlot != this.hoveredSlot) {
         this.onStopHovering(previouslyHoveredSlot);
      }

      this.publishAutotestInventoryProbe();
      graphics.pose().popMatrix();''',
    "inventory render snapshot hook",
)
screen = replace_once(
    screen,
    "   public void extractCarriedItem(final GuiGraphicsExtractor graphics, final int mouseX, final int mouseY) {",
    '''   private void publishAutotestInventoryProbe() {
      if (!PlatformBootSignal.autoTestInventory()) {
         return;
      }

      StringBuilder json = new StringBuilder(512 + this.menu.slots.size() * 96);
      json.append("{\\\\\\"screen\\\\\\":\\\\\\"").append(this.getClass().getSimpleName())
         .append("\\\\\\",\\\\\\"menu\\\\\\":\\\\\\"").append(this.menu.getClass().getSimpleName())
         .append("\\\\\\",\\\\\\"screenWidth\\\\\\":").append(this.width)
         .append(",\\\\\\"screenHeight\\\\\\":").append(this.height)
         .append(",\\\\\\"left\\\\\\":").append(this.leftPos)
         .append(",\\\\\\"top\\\\\\":").append(this.topPos)
         .append(",\\\\\\"imageWidth\\\\\\":").append(this.imageWidth)
         .append(",\\\\\\"imageHeight\\\\\\":").append(this.imageHeight)
         .append(",\\\\\\"slots\\\\\\":[");
      boolean first = true;
      for (Slot slot : this.menu.slots) {
         if (!first) {
            json.append(',');
         }
         first = false;
         ItemStack stack = slot.getItem();
         json.append("{\\\\\\"index\\\\\\":").append(slot.index)
            .append(",\\\\\\"x\\\\\\":").append(this.leftPos + slot.x + 8)
            .append(",\\\\\\"y\\\\\\":").append(this.topPos + slot.y + 8)
            .append(",\\\\\\"active\\\\\\":").append(slot.isActive())
            .append(",\\\\\\"id\\\\\\":\\\\\\"")
            .append(stack.isEmpty() ? "minecraft:air" : BuiltInRegistries.ITEM.getKey(stack.getItem()).toString())
            .append("\\\\\\",\\\\\\"count\\\\\\":").append(stack.isEmpty() ? 0 : stack.getCount())
            .append('}');
      }
      ItemStack carried = this.menu.getCarried();
      json.append("],\\\\\\"carried\\\\\\":{\\\\\\"id\\\\\\":\\\\\\"")
         .append(carried.isEmpty() ? "minecraft:air" : BuiltInRegistries.ITEM.getKey(carried.getItem()).toString())
         .append("\\\\\\",\\\\\\"count\\\\\\":").append(carried.isEmpty() ? 0 : carried.getCount()).append('}');
      if (this.minecraft.player != null) {
         json.append(",\\\\\\"player\\\\\\":{\\\\\\"x\\\\\\":").append(this.minecraft.player.getX())
            .append(",\\\\\\"y\\\\\\":").append(this.minecraft.player.getY())
            .append(",\\\\\\"z\\\\\\":").append(this.minecraft.player.getZ())
            .append(",\\\\\\"yaw\\\\\\":").append(this.minecraft.player.getYRot())
            .append(",\\\\\\"pitch\\\\\\":").append(this.minecraft.player.getXRot());
         json.append('}');
      }
      json.append('}');
      PlatformBootSignal.reportInventoryProbe(json.toString());
   }

   public void extractCarriedItem(final GuiGraphicsExtractor graphics, final int mouseX, final int mouseY) {''',
    "inventory snapshot serializer",
)
write(screen_rel, screen)


# Record block placement on the integrated server only, after setBlock succeeded and the
# single-item consumption path has run. The Playwright test can distinguish a real placement
# from a right-click that merely opened a menu or hit an unusable face.
block_rel = "game/src/main/java/net/minecraft/world/item/BlockItem.java"
block = read(block_rel)
block = replace_once(
    block,
    "import net.minecraft.core.BlockPos;",
    "import net.minecraft.core.BlockPos;\nimport net.minecraft.core.registries.BuiltInRegistries;\nimport net.lax1dude.eaglercraft.v1_8.internal.PlatformBootSignal;",
    "block placement probe imports",
)
block = replace_once(
    block,
    '''      itemStack.consume(1, player);
      return InteractionResult.SUCCESS;''',
    '''      itemStack.consume(1, player);
      if (!level.isClientSide()) {
         PlatformBootSignal.reportAutotestBlockPlacement(
            BuiltInRegistries.BLOCK.getKey(placedState.getBlock()).toString(),
            pos.getX(), pos.getY(), pos.getZ(), itemStack.getCount()
         );
      }
      return InteractionResult.SUCCESS;''',
    "authoritative block placement probe",
)
write(block_rel, block)


# Source guards make the instrumentation explicitly test-only and keep it wired to the real
# inventory, crafting, and block-use classes.
guards_rel = "tools/v37-gpu-upload-budget-tests/source-guards.py"
guards = read(guards_rel)
guards += '''
\\n# Gameplay probe must remain inert in normal builds and report authoritative menu state only
# when the browser autotest flag is explicitly set.
common_platform = (root / "platform/src/main/java/net/lax1dude/eaglercraft/v1_8/internal/PlatformBootSignal.java").read_text()
web_platform = (root / "platform-teavm/src/main/java/net/lax1dude/eaglercraft/v1_8/internal/PlatformBootSignal.java").read_text()
inventory_screen = (root / "game/src/main/java/net/minecraft/client/gui/screens/inventory/AbstractContainerScreen.java").read_text()
create_world = (root / "game/src/main/java/net/minecraft/client/gui/screens/worldselection/CreateWorldScreen.java").read_text()
block_item = (root / "game/src/main/java/net/minecraft/world/item/BlockItem.java").read_text()
assert "autoTestInventory()" in common_platform and "return false;" in common_platform
assert "globalThis.__eaglerAutoTest === 'sp-inventory'" in web_platform
assert "globalThis.__eaglerInventoryProbe === true" in web_platform
assert "publishAutotestInventoryProbe()" in inventory_screen
assert "BuiltInRegistries.ITEM.getKey" in inventory_screen
assert "this.menu.getCarried()" in inventory_screen
assert "this.uiState.setAllowCommands(true)" in create_world
assert "reportAutotestBlockPlacement" in block_item
print("V38 gameplay inventory/block probe source guards PASS")
'''
write(guards_rel, guards)

print("V38 gameplay inventory and block-placement probes applied.")
