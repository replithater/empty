package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

public final class TintMaskValueWriterTest {
   private static final int CELLS = 18 * 18 * 18;
   private static final int MASK_BYTES = (CELLS + 7) >>> 3;
   private static final int PARTIAL_CELLS = CELLS - 2;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static void set(byte[] mask, int cell) {
      mask[cell >>> 3] |= (byte)(1 << (cell & 7));
   }

   private static int validCount(byte[] mask, int tintCellCount) {
      int count = 0;
      for (int cell = 0; cell < tintCellCount; ++cell) {
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) ++count;
      }
      return count;
   }

   private static byte[] legacyOutput(byte[] mask, int[] row, boolean sparse, int tintCellCount) {
      int count = validCount(mask, tintCellCount);
      ByteBuffer out = ByteBuffer.allocate(count * 4).order(ByteOrder.LITTLE_ENDIAN);
      int next = 0;
      for (int cell = 0; cell < tintCellCount; ++cell) {
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
            out.putInt(sparse ? row[next++] : row[cell]);
         }
      }
      return out.array();
   }

   private static byte[] optimizedOutput(byte[] mask, int[] row, boolean sparse, int tintCellCount) {
      int count = validCount(mask, tintCellCount);
      ByteBuffer out = ByteBuffer.allocate(count * 4).order(ByteOrder.LITTLE_ENDIAN);
      TintMaskValueWriter.writePresentValues(out, mask, row, sparse, tintCellCount);
      check(out.position() == count * 4, "optimized writer emits exactly one int per valid set bit");
      return out.array();
   }

   private static void compare(byte[] mask, int tintCellCount, int pass) {
      int count = validCount(mask, tintCellCount);
      int[] sparseValues = new int[count];
      int[] denseValues = new int[tintCellCount];
      int sparseIndex = 0;
      for (int cell = 0; cell < tintCellCount; ++cell) {
         int value = (cell * 0x45D9F3B + pass * 0x9E3779B9) ^ 0x5A17C3;
         denseValues[cell] = value;
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
            sparseValues[sparseIndex++] = value;
         }
      }
      check(Arrays.equals(legacyOutput(mask, sparseValues, true, tintCellCount),
            optimizedOutput(mask, sparseValues, true, tintCellCount)),
         "sparse row byte order mismatch on pattern " + pass);
      check(Arrays.equals(legacyOutput(mask, denseValues, false, tintCellCount),
            optimizedOutput(mask, denseValues, false, tintCellCount)),
         "dense row byte order mismatch on pattern " + pass);
   }


   private static void expectSparseCountMismatch(byte[] mask, int tintCellCount,
         int suppliedCount, String label) {
      ByteBuffer out = ByteBuffer.allocate(suppliedCount * Integer.BYTES).order(ByteOrder.LITTLE_ENDIAN);
      boolean rejected = false;
      try {
         TintMaskValueWriter.writePresentValues(out, mask, new int[suppliedCount], true, tintCellCount);
      } catch (IllegalArgumentException expected) {
         rejected = expected.getMessage().contains("does not match mask population");
      }
      check(rejected, label + " sparse row/mask count mismatch must be rejected");
   }

   public static void main(String[] args) {
      byte[] empty = new byte[MASK_BYTES];
      compare(empty, CELLS, 0);

      byte[] single = new byte[MASK_BYTES];
      set(single, 0);
      set(single, 17);
      set(single, 18);
      set(single, 323);
      set(single, 324);
      set(single, CELLS - 1);
      compare(single, CELLS, 1);

      byte[] sparse = new byte[MASK_BYTES];
      for (int cell = 0; cell < CELLS; cell += 37) set(sparse, cell);
      for (int cell = 13; cell < CELLS; cell += 113) set(sparse, cell);
      compare(sparse, CELLS, 2);
      int sparseCount = validCount(sparse, CELLS);
      expectSparseCountMismatch(sparse, CELLS, sparseCount - 1, "too-few-values");
      expectSparseCountMismatch(sparse, CELLS, sparseCount + 1, "too-many-values");

      byte[] mixed = new byte[MASK_BYTES];
      int state = 0x1234567;
      for (int i = 0; i < 18_000; ++i) {
         state = state * 1664525 + 1013904223;
         if ((state & 7) < 3) set(mixed, (state & 0x7FFFFFFF) % CELLS);
      }
      compare(mixed, CELLS, 3);

      byte[] dense = new byte[MASK_BYTES];
      Arrays.fill(dense, (byte)0xFF);
      compare(dense, CELLS, 4);

      // Partial byte tail: set valid tail bits and deliberately set two invalid padding bits.
      byte[] partial = new byte[(PARTIAL_CELLS + 7) >>> 3];
      for (int cell = 0; cell < PARTIAL_CELLS; cell += 29) set(partial, cell);
      set(partial, PARTIAL_CELLS - 1);
      set(partial, PARTIAL_CELLS);
      set(partial, PARTIAL_CELLS + 1);
      compare(partial, PARTIAL_CELLS, 5);

      byte[] activePrefixMask = new byte[MASK_BYTES];
      set(activePrefixMask, 2);
      set(activePrefixMask, 17);
      set(activePrefixMask, 19);
      int[] capacityRow = {101, 202, 303, 0x7F7F7F7F, 0x6E6E6E6E};
      ByteBuffer activeOut = ByteBuffer.allocate(3 * Integer.BYTES).order(ByteOrder.LITTLE_ENDIAN);
      TintMaskValueWriter.writePresentValues(activeOut, activePrefixMask, capacityRow, 3, true, CELLS);
      activeOut.flip();
      check(activeOut.getInt() == 101 && activeOut.getInt() == 202 && activeOut.getInt() == 303,
         "capacity-backed sparse rows must serialize only their active prefix");
      check(!activeOut.hasRemaining(), "stale capacity tail must not be serialized");

      boolean activeMismatchRejected = false;
      try {
         TintMaskValueWriter.writePresentValues(ByteBuffer.allocate(2 * Integer.BYTES),
            activePrefixMask, capacityRow, 2, true, CELLS);
      } catch (IllegalArgumentException expected) {
         activeMismatchRejected = true;
      }
      check(activeMismatchRejected, "active prefix count must match mask population");

      System.out.println("TintMaskValueWriterTest PASS cells=" + CELLS
         + " patterns=6 sparseAndDense=true partialTail=true fusedCountValidation=true");
   }
}
