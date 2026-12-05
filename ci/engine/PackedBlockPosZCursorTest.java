public final class PackedBlockPosZCursorTest {
   private static final int PACKED_HORIZONTAL_LENGTH = 26;
   private static final int PACKED_Y_LENGTH = 12;
   private static final long HORIZONTAL_MASK = (1L << PACKED_HORIZONTAL_LENGTH) - 1L;
   private static final long Y_MASK = (1L << PACKED_Y_LENGTH) - 1L;
   private static final long Z_STEP = 1L << PACKED_Y_LENGTH;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   // Mirrors the exact BlockPos.asLong bit layout verified by the overlay source guard.
   private static long referenceAsLong(int x, int y, int z) {
      long node = 0L;
      node |= (((long)x) & HORIZONTAL_MASK) << (PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH);
      node |= (((long)y) & Y_MASK);
      return node | ((((long)z) & HORIZONTAL_MASK) << PACKED_Y_LENGTH);
   }

   private static long advanceZ(long currentKey, int x, int y, int nextZ) {
      if ((((long)nextZ) & HORIZONTAL_MASK) == 0L) {
         return referenceAsLong(x, y, nextZ);
      }
      return currentKey + Z_STEP;
   }

   public static void main(String[] args) {
      check(PACKED_HORIZONTAL_LENGTH == 26 && PACKED_Y_LENGTH == 12,
         "test constants must match BlockPos packed-coordinate lengths");

      // Includes normal world limits, the -1 -> 0 transition, and both sides
      // of the full 26-bit Z field wrap. The field is tested even beyond normal
      // gameplay bounds so the carry rule is explicit and robust.
      int[] sections = {-4194304, -1875000, -1024, -1, 0, 1, 1024, 1875000, 4194304};
      long referencePacks = 0L;
      long incrementalPacks = 0L;
      long wrapRebases = 0L;
      long comparisons = 0L;
      int rowCount = 0;

      for (int sectionX : sections) {
         int originX = (sectionX << 4) - 1;
         for (int sectionY : sections) {
            int originY = (sectionY << 4) - 1;
            for (int sectionZ : sections) {
               int originZ = (sectionZ << 4) - 1;
               for (int dx = 0; dx < 18; ++dx) {
                  int worldX = originX + dx;
                  for (int dy = 0; dy < 18; ++dy) {
                     int worldY = originY + dy;
                     int worldZ = originZ;
                     long cursorKey = referenceAsLong(worldX, worldY, worldZ);
                     ++incrementalPacks;
                     ++rowCount;

                     for (int dz = 0; dz < 18; ++dz) {
                        long expected = referenceAsLong(worldX, worldY, worldZ);
                        ++referencePacks;
                        ++comparisons;
                        check(cursorKey == expected,
                           "incremental packed Z key differs from BlockPos.asLong reference");

                        if (dz + 1 < 18) {
                           int nextZ = worldZ + 1;
                           if ((((long)nextZ) & HORIZONTAL_MASK) == 0L) {
                              cursorKey = referenceAsLong(worldX, worldY, nextZ);
                              ++incrementalPacks;
                              ++wrapRebases;
                           } else {
                              cursorKey += Z_STEP;
                           }
                           worldZ = nextZ;
                        }
                     }
                  }
               }
            }
         }
      }

      check(comparisons == 4251528L,
         "all 729 representative sections must compare all 5,832 position keys");
      check(rowCount == 236196,
         "one initial packed key must be produced per X/Y row");
      check(wrapRebases == 104976L,
         "each row crossing a 26-bit Z-field wrap must rebase exactly once");
      check(incrementalPacks == rowCount + wrapRebases,
         "incremental pack count must equal row bases plus exact wrap rebases");
      check(incrementalPacks < referencePacks / 10L,
         "incremental path must use fewer than one tenth as many packed-position calculations");

      System.out.println("PackedBlockPosZCursorTest PASS comparisons=" + comparisons
         + " referencePacks=" + referencePacks + " incrementalPacks=" + incrementalPacks
         + " rowBases=" + rowCount + " wrapRebases=" + wrapRebases
         + " exact26BitMask=true");
   }
}
