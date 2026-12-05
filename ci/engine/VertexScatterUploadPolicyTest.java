package net.minecraft.client.renderer;

public final class VertexScatterUploadPolicyTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      check(!VertexScatterUploadPolicy.useSingleSliceScatter(0), "empty upload must not scatter");
      check(VertexScatterUploadPolicy.useSingleSliceScatter(1), "one slice must use the zero-copy path");
      check(!VertexScatterUploadPolicy.useSingleSliceScatter(2), "multi-slice uploads must retain the packed fallback");
      check(!VertexScatterUploadPolicy.useSingleSliceScatter(6), "six-arena uploads must retain the packed fallback");
      boolean rejected = false;
      try {
         VertexScatterUploadPolicy.useSingleSliceScatter(-1);
      } catch (IllegalArgumentException expected) {
         rejected = true;
      }
      check(rejected, "negative slice counts must be rejected");
      System.out.println("VertexScatterUploadPolicyTest PASS cases=5 singleSliceOnly=true packedFallbackPreserved=true");
   }
}
