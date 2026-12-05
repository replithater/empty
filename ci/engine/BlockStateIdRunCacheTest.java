import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

public final class BlockStateIdRunCacheTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static int[] buildReference(BlockState[] states) {
      int[] ids = new int[states.length];
      for (int i = 0; i < states.length; ++i) {
         ids[i] = Block.getId(states[i]);
      }
      return ids;
   }

   private static boolean[] buildReferenceAir(BlockState[] states) {
      boolean[] air = new boolean[states.length];
      for (int i = 0; i < states.length; ++i) {
         air[i] = states[i].isAir();
      }
      return air;
   }

   private static int[] buildCached(BlockState[] states) {
      int[] ids = new int[states.length];
      BlockState lastState = null;
      int lastId = 0;
      boolean lastStateIsAir = true;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != lastState) {
            lastState = state;
            lastId = Block.getId(state);
            lastStateIsAir = state.isAir();
         }
         ids[i] = lastId;
         // The real snapshot loop consumes this cached flag for its !isAir() branch.
         if (lastStateIsAir) {
            ids[i] |= 0; // Preserve the ID while exercising the same cached property read.
         }
      }
      return ids;
   }

   private static boolean[] buildCachedAir(BlockState[] states) {
      boolean[] air = new boolean[states.length];
      BlockState lastState = null;
      boolean lastStateIsAir = true;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != lastState) {
            lastState = state;
            lastStateIsAir = state.isAir();
         }
         air[i] = lastStateIsAir;
      }
      return air;
   }

   public static void main(String[] args) {
      BlockState stone = new BlockState(1, false);
      BlockState dirt = new BlockState(2, false);
      BlockState grass = new BlockState(3, false);
      BlockState air = new BlockState(0, true);
      BlockState distinctStoneObject = new BlockState(1, false);

      // Long contiguous runs dominate typical same-material terrain scan rows.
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

      Block.resetLookupCalls();
      BlockState.resetAirChecks();
      int[] expected = buildReference(states);
      boolean[] expectedAir = buildReferenceAir(states);
      int referenceLookups = Block.lookupCalls();
      int referenceAirChecks = BlockState.airChecks();

      Block.resetLookupCalls();
      BlockState.resetAirChecks();
      int[] actual = buildCached(states);
      boolean[] actualAir = buildCachedAir(states);
      int cachedLookups = Block.lookupCalls();
      int cachedAirChecks = BlockState.airChecks();

      check(java.util.Arrays.equals(actual, expected),
         "cached palette IDs must exactly match per-cell Block.getId results");
      check(java.util.Arrays.equals(actualAir, expectedAir),
         "cached air-state flags must exactly match per-cell isAir results");

      int identityRuns = 0;
      BlockState previous = null;
      for (BlockState state : states) {
         if (state != previous) {
            ++identityRuns;
            previous = state;
         }
      }

      check(referenceLookups == states.length,
         "reference performs one Block.getId lookup per volume cell");
      check(referenceAirChecks == states.length,
         "reference performs one isAir lookup per volume cell");
      check(cachedLookups == identityRuns,
         "cached Block.getId lookup count follows contiguous identity runs");
      check(cachedAirChecks == identityRuns,
         "cached isAir lookup count follows contiguous identity runs");
      check(cachedLookups < referenceLookups && cachedAirChecks < referenceAirChecks,
         "repeated-state input must reduce both lookup counts");

      // Distinct objects with equal IDs remain distinct identity runs.
      check(stone != distinctStoneObject && Block.getId(stone) == Block.getId(distinctStoneObject),
         "equal-ID state instances remain distinct identities");

      System.out.println("BlockStateIdRunCacheTest PASS cells=" + states.length
         + " identityRuns=" + identityRuns + " cachedIdLookups=" + cachedLookups
         + " referenceIdLookups=" + referenceLookups + " cachedAirChecks=" + cachedAirChecks
         + " referenceAirChecks=" + referenceAirChecks);
   }
}
