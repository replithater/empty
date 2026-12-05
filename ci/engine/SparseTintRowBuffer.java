package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;

/** Reuses sparse tint-value row storage across section snapshot builds. */
public final class SparseTintRowBuffer {
   private static final int MIN_CAPACITY = 16;

   private SparseTintRowBuffer() {
   }

   public static int[] ensureCapacity(final int[] existing, final int required) {
      if (required < 0) {
         throw new IllegalArgumentException("required capacity must not be negative");
      }
      if (existing != null && existing.length >= required) {
         return existing;
      }
      int oldCapacity = existing == null ? 0 : existing.length;
      int doubledCapacity = oldCapacity == 0 ? MIN_CAPACITY : oldCapacity << 1;
      int newCapacity = Math.max(required, doubledCapacity);
      return existing == null ? new int[newCapacity] : Arrays.copyOf(existing, newCapacity);
   }
}
