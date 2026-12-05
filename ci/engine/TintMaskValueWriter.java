package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;

/**
 * Writes the values selected by an LSB-first tint mask in ascending cell order.
 * The sparse/dense mode and partial-byte tail are handled outside the set-bit loop.
 */
public final class TintMaskValueWriter {
   private TintMaskValueWriter() {
   }

   public static void writePresentValues(final ByteBuffer out, final byte[] mask,
         final int[] row, final boolean sparse, final int tintCellCount) {
      if (tintCellCount < 0) {
         throw new IllegalArgumentException("tintCellCount must be non-negative");
      }

      int fullBytes = tintCellCount >>> 3;
      int tailBits = tintCellCount & 7;
      int requiredBytes = fullBytes + (tailBits == 0 ? 0 : 1);
      if (mask.length < requiredBytes) {
         throw new IllegalArgumentException("tint mask is shorter than tintCellCount");
      }

      if (sparse) {
         int next = 0;
         for (int byteIndex = 0; byteIndex < fullBytes; ++byteIndex) {
            int bits = mask[byteIndex] & 0xFF;
            while (bits != 0) {
               out.putInt(row[next++]);
               bits &= bits - 1;
            }
         }
         if (tailBits != 0) {
            int bits = (mask[fullBytes] & 0xFF) & ((1 << tailBits) - 1);
            while (bits != 0) {
               out.putInt(row[next++]);
               bits &= bits - 1;
            }
         }
      } else {
         for (int byteIndex = 0; byteIndex < fullBytes; ++byteIndex) {
            int bits = mask[byteIndex] & 0xFF;
            while (bits != 0) {
               int cell = (byteIndex << 3) + Integer.numberOfTrailingZeros(bits);
               out.putInt(row[cell]);
               bits &= bits - 1;
            }
         }
         if (tailBits != 0) {
            int bits = (mask[fullBytes] & 0xFF) & ((1 << tailBits) - 1);
            while (bits != 0) {
               int cell = (fullBytes << 3) + Integer.numberOfTrailingZeros(bits);
               out.putInt(row[cell]);
               bits &= bits - 1;
            }
         }
      }
   }
}
