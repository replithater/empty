package net.lax1dude.eaglercraft.v1_8.mesh;

public final class TintCellCursorTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static void verify(TintCellCursor cursor, int cell, String phase) {
      cursor.advanceTo(cell);
      int expectedX = cell / (TintCellCursor.DIMENSION * TintCellCursor.DIMENSION);
      int expectedY = (cell / TintCellCursor.DIMENSION) % TintCellCursor.DIMENSION;
      int expectedZ = cell % TintCellCursor.DIMENSION;
      check(cursor.x() == expectedX && cursor.y() == expectedY && cursor.z() == expectedZ,
         phase + " coordinate mismatch at flat cell " + cell);
   }

   public static void main(String[] args) {
      TintCellCursor cursor = new TintCellCursor();

      // Dense codec order: every possible cell, including every row/plane carry.
      cursor.reset();
      for (int cell = 0; cell < TintCellCursor.CELL_COUNT; ++cell) {
         verify(cursor, cell, "dense");
      }

      // Explicit large jumps across Z rows and X/Y planes.
      cursor.reset();
      int[] boundaries = {0, 17, 18, 323, 324, 325, 647, 648, 5830, 5831};
      for (int cell : boundaries) {
         verify(cursor, cell, "boundary");
      }

      // Sparse set-bit pattern with uneven deltas and multiple plane crossings.
      cursor.reset();
      int cell = 0;
      int seed = 0x13579BDF;
      while (cell < TintCellCursor.CELL_COUNT) {
         verify(cursor, cell, "sparse");
         seed = seed * 1664525 + 1013904223;
         int step = ((seed >>> 24) & 0x3F) + 1;
         if (cell == TintCellCursor.CELL_COUNT - 1) break;
         cell = Math.min(TintCellCursor.CELL_COUNT - 1, cell + step);
      }

      // Reset permits reuse for a new resolver mask beginning at cell zero.
      cursor.reset();
      verify(cursor, 0, "reset");
      boolean backwardRejected = false;
      try {
         cursor.advanceTo(1);
         cursor.advanceTo(0);
      } catch (IllegalArgumentException expected) {
         backwardRejected = true;
      }
      check(backwardRejected, "backward indices must be rejected");
      boolean outOfRangeRejected = false;
      cursor.reset();
      try {
         cursor.advanceTo(TintCellCursor.CELL_COUNT);
      } catch (IllegalArgumentException expected) {
         outOfRangeRejected = true;
      }
      check(outOfRangeRejected, "out-of-range indices must be rejected");

      System.out.println("TintCellCursorTest PASS cells=5832 denseAndSparse=true");
   }
}
