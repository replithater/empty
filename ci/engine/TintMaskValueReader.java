package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.util.Arrays;

/**
 * Decodes a mask-selected tint row into its random-access dense representation.
 * Sparse masks use a bulk sentinel fill followed by set-bit reads; dense masks keep
 * the linear single-pass decoder to avoid filling and overwriting the entire row.
 * The present-bit count is validated during this same pass.
 */
public final class TintMaskValueReader {
   private TintMaskValueReader() {
   }

   public static void readPresentValues(final ByteBuffer in, final byte[] mask,
         final int[] row, final int valueCount, final int tintCellCount) {
      if (tintCellCount < 0 || row.length != tintCellCount || valueCount < 0) {
         throw new IllegalArgumentException("invalid tint row dimensions or value count");
      }

      int fullBytes = tintCellCount >>> 3;
      int tailBits = tintCellCount & 7;
      int requiredBytes = fullBytes + (tailBits == 0 ? 0 : 1);
      if (mask.length < requiredBytes) {
         throw new IllegalArgumentException("tint mask is shorter than tintCellCount");
      }

      int actualCount = 0;
      if (valueCount > (tintCellCount >>> 1)) {
         // For dense masks, one linear pass avoids a full sentinel fill plus overwrites.
         for (int cell = 0; cell < tintCellCount; ++cell) {
            if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
               ++actualCount;
               if (actualCount <= valueCount) {
                  row[cell] = in.getInt();
               } else {
                  row[cell] = -1;
               }
            } else {
               row[cell] = -1;
            }
         }
      } else {
         // For sparse masks, initialize absent cells in one bulk fill and only read
         // values at set-bit positions. Padding bits in a partial final byte are ignored.
         Arrays.fill(row, -1);
         for (int byteIndex = 0; byteIndex < fullBytes; ++byteIndex) {
            int bits = mask[byteIndex] & 0xFF;
            while (bits != 0) {
               int cell = (byteIndex << 3) + Integer.numberOfTrailingZeros(bits);
               ++actualCount;
               if (actualCount <= valueCount) {
                  row[cell] = in.getInt();
               }
               bits &= bits - 1;
            }
         }
         if (tailBits != 0) {
            int bits = (mask[fullBytes] & 0xFF) & ((1 << tailBits) - 1);
            while (bits != 0) {
               int cell = (fullBytes << 3) + Integer.numberOfTrailingZeros(bits);
               ++actualCount;
               if (actualCount <= valueCount) {
                  row[cell] = in.getInt();
               }
               bits &= bits - 1;
            }
         }
      }

      if (actualCount != valueCount) {
         throw new IllegalStateException("bad tint value count " + valueCount + ", mask has " + actualCount);
      }
   }
}
