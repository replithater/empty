package net.lax1dude.eaglercraft.v1_8.mesh;

/**
 * Writes sequential block/sky light nibbles into packed byte arrays.
 *
 * <p>Cells are written in ascending order. Each even cell replaces both packed bytes'
 * previous contents; the following odd cell fills the high nibble. This permits reuse
 * of a scratch array without clearing it before a complete sequential fill.</p>
 */
public final class PackedLightNibbles {
   private PackedLightNibbles() {
   }

   public static void write(final byte[] blockLight, final byte[] skyLight,
         final int cell, final int blockValue, final int skyValue) {
      int byteIndex = cell >>> 1;
      if ((cell & 1) == 0) {
         blockLight[byteIndex] = (byte)(blockValue & 0x0F);
         skyLight[byteIndex] = (byte)(skyValue & 0x0F);
      } else {
         blockLight[byteIndex] |= (byte)((blockValue & 0x0F) << 4);
         skyLight[byteIndex] |= (byte)((skyValue & 0x0F) << 4);
      }
   }
}
