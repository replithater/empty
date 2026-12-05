package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

public final class TintMaskValueReaderTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static void set(byte[] mask, int cell) {
      mask[cell >>> 3] |= (byte)(1 << (cell & 7));
   }

   private static int count(byte[] mask, int cellCount) {
      int result = 0;
      for (int cell = 0; cell < cellCount; ++cell) {
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) ++result;
      }
      return result;
   }

   private static ByteBuffer encodedValues(byte[] mask, int cellCount, int salt) {
      int count = count(mask, cellCount);
      ByteBuffer values = ByteBuffer.allocate(count * 4).order(ByteOrder.LITTLE_ENDIAN);
      for (int cell = 0; cell < cellCount; ++cell) {
         if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
            values.putInt((cell * 0x45D9F3B + salt * 0x9E3779B9) ^ 0x7F4A7C15);
         }
      }
      values.flip();
      return values;
   }

   private static int[] legacyDecode(byte[] mask, int cellCount, ByteBuffer encoded) {
      int[] row = new int[cellCount];
      for (int cell = 0; cell < cellCount; ++cell) {
         row[cell] = (mask[cell >>> 3] & (1 << (cell & 7))) != 0 ? encoded.getInt() : -1;
      }
      return row;
   }

   private static void expectCountMismatch(byte[] mask, int cellCount, int headerCount,
         int salt, String label) {
      int actualCount = count(mask, cellCount);
      ByteBuffer encoded = encodedValues(mask, cellCount, salt);
      int[] row = new int[cellCount];
      Arrays.fill(row, 0x5A5A5A5A);
      boolean rejected = false;
      try {
         TintMaskValueReader.readPresentValues(encoded, mask, row, headerCount, cellCount);
      } catch (IllegalStateException expected) {
         rejected = true;
         check(expected.getMessage().contains("bad tint value count"),
            label + " should preserve the codec count-validation error");
      }
      check(rejected, label + " mismatched header count must be rejected");
      int consumedValues = Math.min(actualCount, headerCount);
      check(encoded.position() == consumedValues * 4,
         label + " must not consume beyond the declared or available value count");
   }

   private static void compare(byte[] mask, int cellCount, int salt, String label) {
      ByteBuffer encoded = encodedValues(mask, cellCount, salt);
      ByteBuffer reference = encoded.duplicate().order(ByteOrder.LITTLE_ENDIAN);
      int[] expected = legacyDecode(mask, cellCount, reference);
      int[] actual = new int[cellCount];
      Arrays.fill(actual, 0x5A5A5A5A);
      int count = count(mask, cellCount);

      TintMaskValueReader.readPresentValues(encoded, mask, actual, count, cellCount);

      check(Arrays.equals(actual, expected), label + " decoded row differs from legacy scan");
      check(encoded.position() == encoded.limit(), label + " reader must consume exactly the present values");
   }

   public static void main(String[] args) {
      final int productionCells = 18 * 18 * 18;
      byte[] empty = new byte[(productionCells + 7) >>> 3];
      compare(empty, productionCells, 0, "empty");

      byte[] sparse = new byte[empty.length];
      for (int cell = 0; cell < productionCells; cell += 71) set(sparse, cell);
      set(sparse, productionCells - 1);
      compare(sparse, productionCells, 1, "sparse");

      byte[] medium = new byte[empty.length];
      for (int cell = 0; cell < productionCells; ++cell) {
         if ((cell % 3) == 0) set(medium, cell);
      }
      compare(medium, productionCells, 2, "medium");

      byte[] dense = new byte[empty.length];
      Arrays.fill(dense, (byte)0xFF);
      compare(dense, productionCells, 3, "dense");

      // A partial final byte with set padding bits: only in-range cells may consume data.
      final int partialCells = productionCells - 2;
      byte[] partial = new byte[(partialCells + 7) >>> 3];
      for (int cell = 0; cell < partialCells; cell += 29) set(partial, cell);
      set(partial, partialCells - 1);
      set(partial, partialCells);
      set(partial, partialCells + 1);
      compare(partial, partialCells, 4, "partial-tail");

      // Threshold boundary selects the dense path only above half the possible cells.
      final int thresholdCells = 80;
      byte[] half = new byte[10];
      for (int i = 0; i < 40; ++i) set(half, i);
      compare(half, thresholdCells, 5, "half-density");
      set(half, 79);
      compare(half, thresholdCells, 6, "above-half-density");

      // The decoder itself now validates the header count without a separate mask pass.
      byte[] mismatchMask = new byte[10];
      for (int cell : new int[] {1, 7, 8, 23, 51, 79}) set(mismatchMask, cell);
      expectCountMismatch(mismatchMask, 80, 3, 7, "header-count-too-small");
      expectCountMismatch(mismatchMask, 80, 8, 8, "header-count-too-large");

      System.out.println("TintMaskValueReaderTest PASS productionCells=" + productionCells
         + " patterns=7 sparseAndDense=true partialTail=true fusedCountValidation=true");
   }
}
