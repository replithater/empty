package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;

/**
 * Writes the values selected by an LSB-first tint mask in ascending cell order.
 * Iterating the set bits avoids scanning every possible tint cell when the row is sparse.
 */
public final class TintMaskValueWriter {
   private TintMaskValueWriter() {
   }

   public static void writePresentValues(final ByteBuffer out, final byte[] mask,
         final int[] row, final boolean sparse, final int tintCellCount) {
      int next = 0;
      for (int byteIndex = 0; byteIndex < mask.length; ++byteIndex) {
         int bits = mask[byteIndex] & 0xFF;
         while (bits != 0) {
            int cell = (byteIndex << 3) + Integer.numberOfTrailingZeros(bits);
            if (cell < tintCellCount) {
               out.putInt(sparse ? row[next++] : row[cell]);
            }
            bits &= bits - 1;
         }
      }
   }
}
