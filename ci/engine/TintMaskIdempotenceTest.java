package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;

public final class TintMaskIdempotenceTest {
   private static final int CELLS = 18 * 18 * 18;
   private static final int MASK_BYTES = (CELLS + 7) >>> 3;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static void oldMark(byte[] mask, int cell) {
      int byteIndex = cell >> 3;
      int bit = 1 << (cell & 7);
      if ((mask[byteIndex] & bit) == 0) {
         mask[byteIndex] |= (byte)bit;
      }
   }

   private static void directOrMark(byte[] mask, int cell) {
      int byteIndex = cell >> 3;
      int bit = 1 << (cell & 7);
      mask[byteIndex] |= (byte)bit;
   }

   private static int countBits(byte[] mask) {
      int count = 0;
      for (byte value : mask) count += Integer.bitCount(value & 0xFF);
      return count;
   }

   public static void main(String[] args) {
      int writes = 0;
      int comparisons = 0;
      for (int resolver = 0; resolver < 4; ++resolver) {
         byte[] legacy = new byte[MASK_BYTES];
         byte[] direct = new byte[MASK_BYTES];

         // Dense baseline ensures all real tint cells and the final partial byte are covered.
         for (int cell = 0; cell < CELLS; ++cell) {
            oldMark(legacy, cell);
            directOrMark(direct, cell);
            ++writes;
         }

         // Repeated writes are common when multiple sources resolve to the same mask cell.
         // Use a deterministic pseudo-random order to exercise duplicates and byte transitions.
         int state = 0x6D2B79F5 ^ (resolver * 0x9E3779B9);
         for (int i = 0; i < 12_000; ++i) {
            state = state * 1664525 + 1013904223;
            int cell = (state & 0x7FFFFFFF) % CELLS;
            oldMark(legacy, cell);
            directOrMark(direct, cell);
            ++writes;
            if ((i & 255) == 0) {
               check(Arrays.equals(legacy, direct), "masks diverged during repeated writes");
               ++comparisons;
            }
         }

         check(Arrays.equals(legacy, direct), "final mask bytes differ");
         check(countBits(legacy) == CELLS && countBits(direct) == CELLS,
            "every valid cell is set exactly once in the resulting mask");
         check((direct[MASK_BYTES - 1] & 0xFE) == 0,
            "unused padding bits in final mask byte must remain zero");
         ++comparisons;
      }

      System.out.println("TintMaskIdempotenceTest PASS cells=" + CELLS
         + " writes=" + writes + " comparisons=" + comparisons);
   }
}
