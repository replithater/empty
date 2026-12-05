import net.lax1dude.eaglercraft.v1_8.mesh.SparseTintRowBuffer;

public final class SparseTintRowBufferTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      int[] row = SparseTintRowBuffer.ensureCapacity(null, 10);
      check(row.length >= 10, "first row allocation covers the requested count");
      for (int i = 0; i < 10; ++i) row[i] = 0x120000 + i;

      int[] same = SparseTintRowBuffer.ensureCapacity(row, 7);
      check(same == row, "smaller subsequent rows reuse the same backing array");
      check(same[0] == 0x120000 && same[6] == 0x120006,
         "reuse preserves the prefix until the builder overwrites active values");

      same = SparseTintRowBuffer.ensureCapacity(same, 10);
      check(same == row, "equal-size subsequent rows reuse the same backing array");

      int[] grown = SparseTintRowBuffer.ensureCapacity(row, row.length + 1);
      check(grown != row, "larger tint rows grow the backing array");
      check(grown.length >= row.length + 1, "grown row covers the new count");
      for (int i = 0; i < 10; ++i) {
         check(grown[i] == row[i], "growth preserves the previous prefix");
      }

      int[] maxRow = null;
      for (int count : new int[] {1, 4, 16, 17, 128, 1024, 4096, 5832}) {
         maxRow = SparseTintRowBuffer.ensureCapacity(maxRow, count);
         check(maxRow.length >= count, "capacity covers tint count " + count);
      }
      check(maxRow.length == SparseTintRowBuffer.MAX_CAPACITY,
         "backing row capacity is capped at the maximum possible tint cells");
      check(SparseTintRowBuffer.ensureCapacity(maxRow, 0) == maxRow,
         "empty rows retain reusable capacity without allocating");

      boolean rejectedNegative = false;
      try {
         SparseTintRowBuffer.ensureCapacity(row, -1);
      } catch (IllegalArgumentException expected) {
         rejectedNegative = true;
      }
      check(rejectedNegative, "negative tint counts are rejected");

      boolean rejectedOversize = false;
      try {
         SparseTintRowBuffer.ensureCapacity(row, SparseTintRowBuffer.MAX_CAPACITY + 1);
      } catch (IllegalArgumentException expected) {
         rejectedOversize = true;
      }
      check(rejectedOversize, "counts beyond the tint volume are rejected");

      System.out.println("SparseTintRowBufferTest PASS reuse=true growth=true maxCells="
         + SparseTintRowBuffer.MAX_CAPACITY + " boundedCapacity=true");
   }
}
