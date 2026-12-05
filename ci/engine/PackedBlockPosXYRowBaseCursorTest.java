public final class PackedBlockPosXYRowBaseCursorTest {
   private static final int PACKED_HORIZONTAL_LENGTH = 26;
   private static final int PACKED_Y_LENGTH = 12;
   private static final long HORIZONTAL_MASK = (1L << PACKED_HORIZONTAL_LENGTH) - 1L;
   private static final long Y_MASK = (1L << PACKED_Y_LENGTH) - 1L;
   private static final long Z_STEP = 1L << PACKED_Y_LENGTH;
   private static final long Y_STEP = 1L;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   // Mirrors the exact X/Z 26-bit and Y 12-bit BlockPos.asLong layout.
   private static long referenceAsLong(int x, int y, int z) {
      long node = 0L;
      node |= (((long)x) & HORIZONTAL_MASK) << (PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH);
      node |= (((long)y) & Y_MASK);
      return node | ((((long)z) & HORIZONTAL_MASK) << PACKED_Y_LENGTH);
   }

   public static void main(String[] args) {
      check(PACKED_HORIZONTAL_LENGTH == 26 && PACKED_Y_LENGTH == 12,
         "test constants must match BlockPos packed-coordinate lengths");

      // Include section coordinates whose 18-block capture window crosses:
      // - the 12-bit Y wrap (including negative-to-zero),
      // - the 26-bit Z wrap,
      // - positive and negative horizontal field edges.
      int[] sections = {
         -4194304, -1875000, -1024, -256, -1, 0, 1, 256, 1024, 1875000, 4194304
      };

      long referencePacks = 0L;
      long incrementalPacks = 0L;
      long comparisons = 0L;
      long xRowBases = 0L;
      long yWrapRebases = 0L;
      long zWrapRebases = 0L;

      for (int sectionX : sections) {
         int originX = (sectionX << 4) - 1;
         for (int sectionY : sections) {
            int originY = (sectionY << 4) - 1;
            for (int sectionZ : sections) {
               int originZ = (sectionZ << 4) - 1;
               for (int dx = 0; dx < 18; ++dx) {
                  int worldX = originX + dx;

                  // One exact X/Y/Z packed base for this X slice. The Y field
                  // advances incrementally between rows, except at its 12-bit wrap.
                  long rowBase = referenceAsLong(worldX, originY, originZ);
                  ++incrementalPacks;
                  ++xRowBases;

                  for (int dy = 0; dy < 18; ++dy) {
                     int worldY = originY + dy;
                     long cursorKey = rowBase;
                     int worldZ = originZ;

                     for (int dz = 0; dz < 18; ++dz) {
                        long expected = referenceAsLong(worldX, worldY, worldZ);
                        ++referencePacks;
                        ++comparisons;
                        check(cursorKey == expected,
                           "incremental X/Y/Z packed key differs from BlockPos.asLong reference");

                        if (dz + 1 < 18) {
                           int nextZ = worldZ + 1;
                           if ((((long)nextZ) & HORIZONTAL_MASK) == 0L) {
                              cursorKey = referenceAsLong(worldX, worldY, nextZ);
                              ++incrementalPacks;
                              ++zWrapRebases;
                           } else {
                              cursorKey += Z_STEP;
                           }
                           worldZ = nextZ;
                        }
                     }

                     if (dy + 1 < 18) {
                        int nextY = worldY + 1;
                        if ((((long)nextY) & Y_MASK) == 0L) {
                           // Adding one would carry into Z. Rebuild the row base.
                           rowBase = referenceAsLong(worldX, nextY, originZ);
                           ++incrementalPacks;
                           ++yWrapRebases;
                        } else {
                           rowBase += Y_STEP;
                        }
                     }
                  }
               }
            }
         }
      }

      check(comparisons == 7762392L,
         "all 1,331 representative sections must compare all 5,832 position keys");
      check(referencePacks == comparisons,
         "reference path must pack one position per snapshot cell");
      check(xRowBases == 23958L,
         "one initial packed key must be produced for each X slice");
      check(yWrapRebases == 17424L,
         "each 12-bit Y-field wrap must rebase the row key exactly once per X slice");
      check(zWrapRebases == 156816L,
         "each 26-bit Z-field wrap must rebase exactly once per X/Y row");
      check(incrementalPacks == xRowBases + yWrapRebases + zWrapRebases,
         "incremental pack count must equal X bases plus Y/Z wrap rebases");
      check(incrementalPacks == 198198L,
         "combined X/Y row-base and Z cursor pack count must remain deterministic");
      check(incrementalPacks < referencePacks / 30L,
         "incremental packed-key path must use fewer than one thirtieth as many pack calculations");

      System.out.println("PackedBlockPosXYRowBaseCursorTest PASS comparisons=" + comparisons
         + " referencePacks=" + referencePacks + " incrementalPacks=" + incrementalPacks
         + " xRowBases=" + xRowBases + " yWrapRebases=" + yWrapRebases
         + " zWrapRebases=" + zWrapRebases + " exact26BitAnd12BitMasks=true");
   }
}
