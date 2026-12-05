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

   private static int[] buildCached(BlockState[] states) {
      int[] ids = new int[states.length];
      BlockState lastState = null;
      int lastId = 0;
      for (int i = 0; i < states.length; ++i) {
         BlockState state = states[i];
         if (state != lastState) {
            lastState = state;
            lastId = Block.getId(state);
         }
         ids[i] = lastId;
      }
      return ids;
   }

   public static void main(String[] args) {
      BlockState stone = new BlockState(1);
      BlockState dirt = new BlockState(2);
      BlockState grass = new BlockState(3);
      BlockState distinctStoneObject = new BlockState(1);

      // Long contiguous runs dominate typical same-material terrain scan rows.
      BlockState[] states = new BlockState[18 * 18 * 18];
      int cursor = 0;
      BlockState[] pattern = {stone, dirt, dirt, dirt, grass, grass, stone, distinctStoneObject};
      int[] runLengths = {1, 2, 64, 18, 127, 256, 3, 11};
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
      int[] expected = buildReference(states);
      int referenceLookups = Block.lookupCalls();

      Block.resetLookupCalls();
      int[] actual = buildCached(states);
      int cachedLookups = Block.lookupCalls();

      check(java.util.Arrays.equals(actual, expected),
         "cached palette IDs must exactly match per-cell Block.getId results");
      int identityRuns = 0;
      BlockState previous = null;
      for (BlockState state : states) {
         if (state != previous) {
            ++identityRuns;
            previous = state;
         }
      }
      check(referenceLookups == states.length,
         "reference performs one lookup per volume cell");
      check(cachedLookups == identityRuns,
         "cached lookup count follows contiguous identity runs");
      check(cachedLookups < referenceLookups,
         "representative repeated-state input must reduce palette ID lookups");

      // Distinct objects with equal IDs must still cause a cache miss, not identity aliasing.
      check(stone != distinctStoneObject && Block.getId(stone) == Block.getId(distinctStoneObject),
         "equal-ID state instances remain distinct identities");

      System.out.println("BlockStateIdRunCacheTest PASS cells=" + states.length
         + " identityRuns=" + identityRuns + " cachedLookups=" + cachedLookups
         + " referenceLookups=" + referenceLookups);
   }
}
