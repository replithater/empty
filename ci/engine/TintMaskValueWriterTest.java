package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

public final class TintMaskValueWriterTest {
   private static final int CELLS = 18 * 18 * 18;
   private static final int MASK_BYTES = (CELLS + 7) >>> 3;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static void set(byte[] mask, int cell) {
      mask[cell >>> 3] |= (byte)(1 << (cell & 7));
   }

   private static byte[] legacyOutput(byte[] mask, int[] row, boolean sparse) {
      int count = 0;
      for (byte b : mask) count += Integer.bitCount(b & 0xFF);
      ByteBuffer out = ByteBuffer.allocate(count * 4).order(ByteOrder.LITTLE_ENDIAN);
      int next = 0;
      for (int cell = 0; cell < CELLS; ++cell) {
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
            out.putInt(sparse ? row[next++] : row[cell]);
         }
      }
      return out.array();
   }

   private static byte[] optimizedOutput(byte[] mask, int[] row, boolean sparse) {
      int count = 0;
      for (byte b : mask) count += Integer.bitCount(b & 0xFF);
      ByteBuffer out = ByteBuffer.allocate(count * 4).order(ByteOrder.LITTLE_ENDIAN);
      TintMaskValueWriter.writePresentValues(out, mask, row, sparse, CELLS);
      check(out.position() == count * 4, "optimized writer must emit exactly one int per present bit");
      return out.array();
   }

   private static void compare(byte[] mask, int pass) {
      int count = 0;
      for (byte b : mask) count += Integer.bitCount(b & 0xFF);
      int[] sparseValues = new int[count];
      int[] denseValues = new int[CELLS];
      int sparseIndex = 0;
      for (int cell = 0; cell < CELLS; ++cell) {
         int value = (cell * 0x45D9F3B + pass * 0x9E3779B9) ^ 0x5A17C3;
         denseValues[cell] = value;
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
            sparseValues[sparseIndex++] = value;
         }
      }
      check(Arrays.equals(legacyOutput(mask, sparseValues, true),
            optimizedOutput(mask, sparseValues, true)),
         "sparse row byte order mismatch on pattern " + pass);
      check(Arrays.equals(legacyOutput(mask, denseValues, false),
            optimizedOutput(mask, denseValues, false)),
         "dense row byte order mismatch on pattern " + pass);
   }

   public static void main(String[] args) {
      byte[] empty = new byte[MASK_BYTES];
      compare(empty, 0);

      byte[] single = new byte[MASK_BYTES];
      set(single, 0);
      set(single, 17);
      set(single, 18);
      set(single, 323);
      set(single, 324);
      set(single, CELLS - 1);
      compare(single, 1);

      byte[] sparse = new byte[MASK_BYTES];
      for (int cell = 0; cell < CELLS; cell += 37) set(sparse, cell);
      for (int cell = 13; cell < CELLS; cell += 113) set(sparse, cell);
      compare(sparse, 2);

      byte[] mixed = new byte[MASK_BYTES];
      int state = 0x1234567;
      for (int i = 0; i < 18_000; ++i) {
         state = state * 1664525 + 1013904223;
         if ((state & 7) < 3) set(mixed, (state & 0x7FFFFFFF) % CELLS);
      }
      compare(mixed, 3);

      byte[] dense = new byte[MASK_BYTES];
      Arrays.fill(dense, (byte)0xFF);
      compare(dense, 4);

      System.out.println("TintMaskValueWriterTest PASS cells=" + CELLS
         + " patterns=5 sparseAndDense=true");
   }
}
