public final class SectionCenterIndexTest {
   private static void check(boolean condition, String message) {
      if (!condition) {
         throw new AssertionError(message);
      }
   }

   public static void main(String[] args) {
      int[] sections = {-32768, -1024, -1, 0, 1, 1024, 32767};
      int checks = 0;

      for (int sectionX : sections) {
         for (int sectionY : sections) {
            for (int sectionZ : sections) {
               int worldMinX = sectionX << 4;
               int worldMinY = sectionY << 4;
               int worldMinZ = sectionZ << 4;

               // WorkerRenderSectionRegion.load() already computes these once per snapshot.
               int volOriginX = worldMinX - 1;
               int volOriginY = worldMinY - 1;
               int volOriginZ = worldMinZ - 1;

               for (int dx = 0; dx < 16; ++dx) {
                  for (int dy = 0; dy < 16; ++dy) {
                     for (int dz = 0; dz < 16; ++dz) {
                        int wx = worldMinX + dx;
                        int wy = worldMinY + dy;
                        int wz = worldMinZ + dz;

                        // Original center lookup arithmetic.
                        int oldX = wx - (sectionX << 4) + 1;
                        int oldY = wy - (sectionY << 4) + 1;
                        int oldZ = wz - (sectionZ << 4) + 1;
                        int oldCell = (oldX * 18 + oldY) * 18 + oldZ;

                        // Optimized lookup uses the already-cached [-1] volume origins.
                        int newX = wx - volOriginX;
                        int newY = wy - volOriginY;
                        int newZ = wz - volOriginZ;
                        int newCell = (newX * 18 + newY) * 18 + newZ;

                        check(oldX == newX && oldY == newY && oldZ == newZ,
                           "cached local coordinates differ from original formula");
                        check(oldCell == newCell, "cached center palette index differs from original formula");
                        check(newX >= 1 && newX <= 16 && newY >= 1 && newY <= 16
                           && newZ >= 1 && newZ <= 16,
                           "center coordinates must remain within the inner 16-cube");
                        check(newCell >= 0 && newCell < 18 * 18 * 18,
                           "flattened index must remain inside the captured 18-cube");
                        ++checks;
                     }
                  }
               }
            }
         }
      }

      int expectedChecks = sections.length * sections.length * sections.length * 16 * 16 * 16;
      check(checks == expectedChecks, "unexpected exhaustive coordinate count: " + checks);
      System.out.println("SectionCenterIndexTest PASS coordinates=" + checks
         + " cachedOriginsEquivalent=true");
   }
}
