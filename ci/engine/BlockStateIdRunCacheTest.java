import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

public final class BlockStateIdRunCacheTest {
   private static final class Results {
      final int[] ids;
      final boolean[] air;

      Results(int size) {
         this.ids = new int[size];
         this.air = new boolean[size];
      }
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static Results buildReference(BlockState[] states) {
      Results result = new Results(states.length);
      for (int i = 0; i < states.length; ++i) {
         result.ids[i] = Block.getId(states[i]);
         result.air[i] = states[i].isAir();
      }
      return result;
   }

   private static Results buildCached(BlockState[] states) {
      Results result = new Results(states.length);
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
         result.ids[i] = lastId;
         result.air[i] = lastStateIsAir;
      }
      return result;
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
      Results expected = buildReference(states);
      int referenceLookups = Block.lookupCalls();
      int referenceAirChecks = BlockState.airChecks();

      Block.resetLookupCalls();
      BlockState.resetAirChecks();
      Results actual = buildCached(states);
      int cachedLookups = Block.lookupCalls();
      int cachedAirChecks = BlockState.airChecks();

      check(java.util.Arrays.equals(actual.ids, expected.ids),
         "cached palette IDs must exactly match per-cell Block.getId results");
      check(java.util.Arrays.equals(actual.air, expected.air),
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
