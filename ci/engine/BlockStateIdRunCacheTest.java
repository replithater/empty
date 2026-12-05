import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

public final class BlockStateIdRunCacheTest {
   private static final class PaletteMap {
      final int[] ids = new int[8];
      final int[] indices = new int[8];
      int size;
      int lookups;

      int get(int id) {
         ++lookups;
         for (int i = 0; i < size; ++i) {
            if (ids[i] == id) return indices[i];
         }
         return -1;
      }

      void put(int id, int index) {
         for (int i = 0; i < size; ++i) {
            if (ids[i] == id) {
               indices[i] = index;
               return;
            }
         }
         if (size >= ids.length) throw new AssertionError("palette test map capacity exceeded");
         ids[size] = id;
         indices[size] = index;
         ++size;
      }
   }

   private static final class Results {
      final int[] ids;
      final boolean[] air;
      final int[] paletteIndices;
      final int[] paletteIds;
      final boolean[] blockEntityCandidates;
      int paletteSize;
      int tintSourceLookups;

      Results(int size) {
         this.ids = new int[size];
         this.air = new boolean[size];
         this.paletteIndices = new int[size];
         this.paletteIds = new int[8];
         this.blockEntityCandidates = new boolean[size];
      }

      void capturePalette(PaletteMap map) {
         this.paletteSize = map.size;
         System.arraycopy(map.ids, 0, this.paletteIds, 0, map.size);
      }
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static boolean isCenterCell(int cell) {
      int z = cell % 18;
      int y = (cell / 18) % 18;
      int x = cell / (18 * 18);
      return x > 0 && x < 17 && y > 0 && y < 17 && z > 0 && z < 17;
   }

   private static Results buildReference(BlockState[] states, PaletteMap paletteMap) {
      Results result = new Results(states.length);
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         int id = Block.getId(state);
         result.ids[i] = id;
         result.air[i] = state.isAir();
         int paletteIndex = paletteMap.get(id);
         if (paletteIndex < 0) {
            paletteIndex = paletteMap.size;
            paletteMap.put(id, paletteIndex);
         }
         result.paletteIndices[i] = paletteIndex;
         if (isCenterCell(i) && !result.air[i]) {
            ++result.tintSourceLookups;
            if (state.hasBlockEntity()) {
               result.blockEntityCandidates[i] = true;
            }
         }
      }
      result.capturePalette(paletteMap);
      return result;
   }

   private static Results buildCached(BlockState[] states, PaletteMap paletteMap) {
      Results result = new Results(states.length);
      BlockState lastState = null;
      int lastId = 0;
      int lastPaletteIndex = -1;
      boolean lastStateIsAir = true;
      boolean lastCenterMetadataResolved = false;
      boolean lastCenterStateHasBlockEntity = false;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != lastState) {
            lastState = state;
            lastId = Block.getId(state);
            lastStateIsAir = state.isAir();
            lastPaletteIndex = paletteMap.get(lastId);
            if (lastPaletteIndex < 0) {
               lastPaletteIndex = paletteMap.size;
               paletteMap.put(lastId, lastPaletteIndex);
            }
            // One transition resets every lazily-populated center-state metadata field.
            lastCenterMetadataResolved = false;
         }
         result.ids[i] = lastId;
         result.air[i] = lastStateIsAir;
         result.paletteIndices[i] = lastPaletteIndex;

         if (isCenterCell(i) && !lastStateIsAir) {
            if (!lastCenterMetadataResolved) {
               lastCenterMetadataResolved = true;
               lastCenterStateHasBlockEntity = state.hasBlockEntity();
               ++result.tintSourceLookups;
            }
            if (lastCenterStateHasBlockEntity) {
               result.blockEntityCandidates[i] = true;
            }
         }
      }
      result.capturePalette(paletteMap);
      return result;
   }

   private static int countCenterMetadataRuns(BlockState[] states, boolean[] air) {
      BlockState lastState = null;
      boolean metadataResolved = false;
      int runs = 0;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != lastState) {
            lastState = state;
            metadataResolved = false;
         }
         if (isCenterCell(i) && !air[i] && !metadataResolved) {
            metadataResolved = true;
            ++runs;
         }
      }
      return runs;
   }

   public static void main(String[] args) {
      BlockState stone = new BlockState(1, false);
      BlockState dirt = new BlockState(2, false);
      BlockState grass = new BlockState(3, false, true);
      BlockState air = new BlockState(0, true);
      BlockState distinctStoneObject = new BlockState(1, false);

      // Long contiguous runs dominate typical same-material terrain scan rows.
      // A distinct object with the same global ID must reuse the palette slot
      // without being conflated with the preceding identity run.
      BlockState[] states = new BlockState[18 * 18 * 18];
      int cursor = 0;
      BlockState[] pattern = {stone, dirt, dirt, dirt, grass, grass, air, stone, distinctStoneObject};
      int[] runLengths = {1, 2, 64, 18, 127, 256, 31, 3, 11};
      int run = 0;
      while (cursor < states.length) {
         BlockState next = pattern[run % pattern.length];
         int length = runLengths[run % runLengths.length];
         int end = Math.min(states.length, cursor + length);
         while (cursor < end) {
            states[cursor++] = next;
         }
         ++run;
      }

      PaletteMap referencePalette = new PaletteMap();
      Block.resetLookupCalls();
      BlockState.resetAirChecks();
      BlockState.resetBlockEntityChecks();
      Results expected = buildReference(states, referencePalette);
      int referenceLookups = Block.lookupCalls();
      int referenceAirChecks = BlockState.airChecks();
      int referencePaletteLookups = referencePalette.lookups;
      int referenceBlockEntityChecks = BlockState.blockEntityChecks();

      PaletteMap cachedPalette = new PaletteMap();
      Block.resetLookupCalls();
      BlockState.resetAirChecks();
      BlockState.resetBlockEntityChecks();
      Results actual = buildCached(states, cachedPalette);
      int cachedLookups = Block.lookupCalls();
      int cachedAirChecks = BlockState.airChecks();
      int cachedPaletteLookups = cachedPalette.lookups;
      int cachedBlockEntityChecks = BlockState.blockEntityChecks();

      check(java.util.Arrays.equals(actual.ids, expected.ids),
         "cached palette IDs must exactly match per-cell Block.getId results");
      check(java.util.Arrays.equals(actual.air, expected.air),
         "cached air-state flags must exactly match per-cell isAir results");
      check(java.util.Arrays.equals(actual.paletteIndices, expected.paletteIndices),
         "cached palette indices must exactly match per-cell palette map results");
      check(java.util.Arrays.equals(actual.blockEntityCandidates, expected.blockEntityCandidates),
         "cached block-entity candidates must exactly match per-cell capability checks");
      check(actual.paletteSize == expected.paletteSize
         && java.util.Arrays.equals(actual.paletteIds, expected.paletteIds),
         "cached palette contents and insertion order must match the reference");

      int identityRuns = 0;
      BlockState previous = null;
      int stonePaletteIndex = -1;
      int distinctStonePaletteIndex = -1;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != previous) {
            ++identityRuns;
            previous = state;
         }
         if (state == stone) stonePaletteIndex = actual.paletteIndices[i];
         if (state == distinctStoneObject) distinctStonePaletteIndex = actual.paletteIndices[i];
      }

      int centerMetadataRuns = countCenterMetadataRuns(states, actual.air);
      check(referenceLookups == states.length,
         "reference performs one Block.getId lookup per volume cell");
      check(referenceAirChecks == states.length,
         "reference performs one isAir lookup per volume cell");
      check(referencePaletteLookups == states.length,
         "reference performs one palette map lookup per volume cell");
      check(referenceBlockEntityChecks > centerMetadataRuns,
         "reference performs one block-entity capability check per eligible interior cell");
      check(expected.tintSourceLookups > centerMetadataRuns,
         "reference performs one tint-source lookup per eligible interior cell");
      check(cachedLookups == identityRuns,
         "cached Block.getId lookup count follows contiguous identity runs");
      check(cachedAirChecks == identityRuns,
         "cached isAir lookup count follows contiguous identity runs");
      check(cachedPaletteLookups == identityRuns,
         "cached palette map lookup count follows contiguous identity runs");
      check(cachedBlockEntityChecks == centerMetadataRuns,
         "cached block-entity capability lookup count follows shared center metadata runs");
      check(actual.tintSourceLookups == centerMetadataRuns,
         "cached tint-source lookup count follows the same shared center metadata runs");
      check(cachedLookups < referenceLookups && cachedAirChecks < referenceAirChecks
         && cachedPaletteLookups < referencePaletteLookups
         && cachedBlockEntityChecks < referenceBlockEntityChecks
         && actual.tintSourceLookups < expected.tintSourceLookups,
         "repeated-state input must reduce all palette and center metadata lookups");
      check(stone != distinctStoneObject && Block.getId(stone) == Block.getId(distinctStoneObject),
         "equal-ID state instances remain distinct identities");
      check(stonePaletteIndex >= 0 && stonePaletteIndex == distinctStonePaletteIndex,
         "different state instances with the same global ID must share one palette index");

      System.out.println("BlockStateIdRunCacheTest PASS cells=" + states.length
         + " identityRuns=" + identityRuns + " cachedIdLookups=" + cachedLookups
         + " referenceIdLookups=" + referenceLookups + " cachedAirChecks=" + cachedAirChecks
         + " referenceAirChecks=" + referenceAirChecks + " cachedPaletteLookups="
         + cachedPaletteLookups + " referencePaletteLookups=" + referencePaletteLookups
         + " cachedBlockEntityChecks=" + cachedBlockEntityChecks
         + " referenceBlockEntityChecks=" + referenceBlockEntityChecks
         + " cachedTintSourceLookups=" + actual.tintSourceLookups
         + " referenceTintSourceLookups=" + expected.tintSourceLookups
         + " centerMetadataRuns=" + centerMetadataRuns);
   }
}
