import java.util.Arrays;
import net.lax1dude.eaglercraft.v1_8.mesh.PackedLightNibbles;

public final class PackedLightNibblesTest {
   private static final int CELLS = 18 * 18 * 18;
   private static final int BYTES = (CELLS + 1) >>> 1;

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static int readNibble(byte[] values, int cell) {
      int packed = values[cell >>> 1] & 0xFF;
      return (cell & 1) == 0 ? packed & 0x0F : packed >>> 4;
   }

   public static void main(String[] args) {
      byte[] blockLight = new byte[BYTES];
      byte[] skyLight = new byte[BYTES];

      // Reuse dirty arrays twice. Every old nibble must be overwritten without a clear.
      for (int pass = 0; pass < 2; ++pass) {
         Arrays.fill(blockLight, (byte)0xFF);
         Arrays.fill(skyLight, (byte)0xFF);
         int[] expectedBlock = new int[CELLS];
         int[] expectedSky = new int[CELLS];

         for (int cell = 0; cell < CELLS; ++cell) {
            int block = (cell * 7 + pass * 3 + 5) & 0x0F;
            int sky = (cell * 11 + pass * 9 + 2) & 0x0F;
            expectedBlock[cell] = block;
            expectedSky[cell] = sky;
            PackedLightNibbles.write(blockLight, skyLight, cell, block, sky);
         }

         for (int cell = 0; cell < CELLS; ++cell) {
            check(readNibble(blockLight, cell) == expectedBlock[cell],
               "block-light nibble mismatch at cell " + cell + " pass " + pass);
            check(readNibble(skyLight, cell) == expectedSky[cell],
               "sky-light nibble mismatch at cell " + cell + " pass " + pass);
         }
      }

      System.out.println("PackedLightNibblesTest PASS cells=" + CELLS + " reusedBufferOverwrite=true");
   }
}
