package net.lax1dude.eaglercraft.v1_8.mesh;

public final class VolumeCellBoundsTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static int originalCell(int x, int y, int z, int dimension) {
      if (x < 0 || y < 0 || z < 0
            || x >= dimension || y >= dimension || z >= dimension) {
         return -1;
      }
      return (x * dimension + y) * dimension + z;
   }

   private static int optimizedCell(int x, int y, int z, int dimension) {
      if ((x | y | z) < 0
            || x >= dimension || y >= dimension || z >= dimension) {
         return -1;
      }
      return (x * dimension + y) * dimension + z;
   }

   public static void main(String[] args) {
      final int dimension = 18;
      int comparisons = 0;

      // Exhaust the neighborhood around every valid coordinate boundary.
      for (int x = -20; x <= dimension + 20; ++x) {
         for (int y = -20; y <= dimension + 20; ++y) {
            for (int z = -20; z <= dimension + 20; ++z) {
               int expected = originalCell(x, y, z, dimension);
               int actual = optimizedCell(x, y, z, dimension);
               check(actual == expected, "index mismatch for (" + x + "," + y + "," + z + ")");
               if (actual >= 0) {
                  check(actual < dimension * dimension * dimension, "valid index must remain in volume");
               }
               ++comparisons;
            }
         }
      }

      // Integer extremes ensure sign folding still catches each negative axis.
      int[] extremes = {Integer.MIN_VALUE, -1, 0, 17, 18, Integer.MAX_VALUE};
      for (int x : extremes) {
         for (int y : extremes) {
            for (int z : extremes) {
               check(optimizedCell(x, y, z, dimension) == originalCell(x, y, z, dimension),
                  "integer extreme mismatch");
               ++comparisons;
            }
         }
      }

      System.out.println("VolumeCellBoundsTest PASS comparisons=" + comparisons
         + " oldPredicateEquivalent=true");
   }
}
