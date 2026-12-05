package net.minecraft.client.renderer;

/** Selects the zero-copy WebGL vertex-slice path only when it costs no extra GPU writes. */
public final class VertexScatterUploadPolicy {
   private VertexScatterUploadPolicy() {
   }

   public static boolean useSingleSliceScatter(int sliceCount) {
      if (sliceCount < 0) {
         throw new IllegalArgumentException("sliceCount cannot be negative");
      }
      return sliceCount == 1;
   }
}
