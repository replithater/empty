package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;

/**
 * Writes the values selected by an LSB-first tint mask in ascending cell order.
 * Sparse row-count validation is fused into the set-bit pass; partial-byte padding is excluded.
 */
public final class TintMaskValueWriter {
   private TintMaskValueWriter() {
   }

   public static void writePresentValues(final ByteBuffer out, final byte[] mask,
         final int[] row, final boolean sparse, final int tintCellCount) {
      writePresentValues(out, mask, row, row.length, sparse, tintCellCount);
   }

   /** Writes only the active prefix when a sparse row retains spare capacity. */
   public static void writePresentValues(final ByteBuffer out, final byte[] mask,
         final int[] row, final int activeCount, final boolean sparse, final int tintCellCount) {
      if (activeCount < 0 || activeCount > row.length) {
         throw new IllegalArgumentException("active sparse tint count exceeds row capacity");
      }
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
            if (bits != 0) {
               int byteCount = Integer.bitCount(bits);
               if (byteCount > activeCount - next) {
                  throw new IllegalArgumentException("sparse tint row length does not match mask population");
               }
               while (bits != 0) {
                  out.putInt(row[next++]);
                  bits &= bits - 1;
               }
            }
         }
         if (tailBits != 0) {
            int bits = (mask[fullBytes] & 0xFF) & ((1 << tailBits) - 1);
            if (bits != 0) {
               int byteCount = Integer.bitCount(bits);
               if (byteCount > activeCount - next) {
                  throw new IllegalArgumentException("sparse tint row length does not match mask population");
               }
               while (bits != 0) {
                  out.putInt(row[next++]);
                  bits &= bits - 1;
               }
            }
         }
         if (next != activeCount) {
            throw new IllegalArgumentException("sparse tint row length does not match mask population");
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
