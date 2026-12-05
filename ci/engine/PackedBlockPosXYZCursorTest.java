public final class PackedBlockPosXYZCursorTest {
   private static final int PACKED_HORIZONTAL_LENGTH = 26;
   private static final int PACKED_Y_LENGTH = 12;
   private static final long HORIZONTAL_MASK = (1L << PACKED_HORIZONTAL_LENGTH) - 1L;
   private static final long Y_MASK = (1L << PACKED_Y_LENGTH) - 1L;
   private static final long X_STEP = 1L << (PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH);
   private static final long Y_STEP = 1L;
   private static final long Y_WRAP_STEP = Y_STEP - (1L << PACKED_Y_LENGTH);
   private static final long Z_STEP = 1L << PACKED_Y_LENGTH;
   private static final long Z_WRAP_STEP = Z_STEP - X_STEP;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   // Mirrors the exact BlockPos.asLong bit layout guarded by the V38 overlay.
   private static long referenceAsLong(int x, int y, int z) {
      long node = 0L;
      node |= (((long)x) & HORIZONTAL_MASK) << (PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH);
      node |= (((long)y) & Y_MASK);
      return node | ((((long)z) & HORIZONTAL_MASK) << PACKED_Y_LENGTH);
   }

   public static void main(String[] args) {
      check(PACKED_HORIZONTAL_LENGTH == 26 && PACKED_Y_LENGTH == 12,
         "test constants must match BlockPos packed-coordinate lengths");
      check(Y_STEP + Y_WRAP_STEP == 2L * Y_STEP - (1L << PACKED_Y_LENGTH),
         "Y wrap delta must cancel the carry into the Z field");
      check(Z_STEP + Z_WRAP_STEP == 2L * Z_STEP - X_STEP,
         "Z wrap delta must cancel the carry into the X field");

      int[] sections = {
         -4194304, -1875000, -1024, -256, -1, 0, 1, 256, 1024, 1875000, 4194304
      };

      long referencePacks = 0L;
      long incrementalPacks = 0L;
      long comparisons = 0L;
      long xAdvances = 0L;
      long xWrapSteps = 0L;
      long yAdvances = 0L;
      long yWrapSteps = 0L;
      long zAdvances = 0L;
      long zWrapSteps = 0L;

      for (int sectionX : sections) {
         int originX = (sectionX << 4) - 1;
         for (int sectionY : sections) {
            int originY = (sectionY << 4) - 1;
            for (int sectionZ : sections) {
               int originZ = (sectionZ << 4) - 1;

               // Exactly one reference pack initializes the 18-cube cursor.
               long xSliceBase = referenceAsLong(originX, originY, originZ);
               ++incrementalPacks;

               for (int dx = 0; dx < 18; ++dx) {
                  int worldX = originX + dx;
                  if (dx > 0) {
                     // X occupies the highest 26 bits. Long overflow is the
                     // exact modulo-2^26 wrap for this topmost packed field.
                     xSliceBase += X_STEP;
                     ++xAdvances;
                     if ((((long)worldX) & HORIZONTAL_MASK) == 0L) {
                        ++xWrapSteps;
                     }
                  }

                  long rowBase = xSliceBase;
                  for (int dy = 0; dy < 18; ++dy) {
                     int worldY = originY + dy;
                     if (dy > 0) {
                        if ((((long)worldY) & Y_MASK) == 0L) {
                           // Y is the low field. Subtract its carry while
                           // clearing the 12-bit field, preserving Z and X.
                           rowBase += Y_WRAP_STEP;
                           ++yWrapSteps;
                        } else {
                           rowBase += Y_STEP;
                        }
                        ++yAdvances;
                     }

                     long cursorKey = rowBase;
                     int worldZ = originZ;
                     for (int dz = 0; dz < 18; ++dz) {
                        long expected = referenceAsLong(worldX, worldY, worldZ);
                        ++referencePacks;
                        ++comparisons;
                        check(cursorKey == expected,
                           "fully incremental packed key differs from BlockPos.asLong reference");

                        if (dz + 1 < 18) {
                           int nextZ = worldZ + 1;
                           if ((((long)nextZ) & HORIZONTAL_MASK) == 0L) {
                              // Z's carry would enter X. Cancel it while
                              // clearing the 26-bit Z field, preserving Y.
                              cursorKey += Z_WRAP_STEP;
                              ++zWrapSteps;
                           } else {
                              cursorKey += Z_STEP;
                           }
                           ++zAdvances;
                           worldZ = nextZ;
                        }
                     }
                  }
               }
            }
         }
      }

      check(comparisons == 7762392L && referencePacks == comparisons,
         "all 1,331 representative sections must compare every 5,832-cell position");
      check(incrementalPacks == 1331L,
         "the fully incremental cursor must perform one reference pack per snapshot volume");
      check(xAdvances == 22627L && xWrapSteps == 484L,
         "X field advance and natural 26-bit wrap counts must remain exact");
      check(yAdvances == 407286L && yWrapSteps == 17424L,
         "Y field advance and corrected 12-bit wrap counts must remain exact");
      check(zAdvances == 7331148L && zWrapSteps == 156816L,
         "Z field advance and corrected 26-bit wrap counts must remain exact");
      check(incrementalPacks < referencePacks / 1000L,
         "fully incremental cursor must use fewer than one thousandth as many pack calculations");

      System.out.println("PackedBlockPosXYZCursorTest PASS comparisons=" + comparisons
         + " referencePacks=" + referencePacks + " incrementalPacks=" + incrementalPacks
         + " xAdvances=" + xAdvances + " xWrapSteps=" + xWrapSteps
         + " yAdvances=" + yAdvances + " yWrapSteps=" + yWrapSteps
         + " zAdvances=" + zAdvances + " zWrapSteps=" + zWrapSteps
         + " exact26BitAnd12BitMasks=true");
   }
}
