package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;

/**
 * Reuses sparse tint-value row storage across section snapshot builds.
 * Each resolver row is bounded by the 18x18x18 tint volume.
 */
public final class SparseTintRowBuffer {
   public static final int MAX_CAPACITY = 18 * 18 * 18;
   private static final int MIN_CAPACITY = 16;

   private SparseTintRowBuffer() {
   }

   public static int[] ensureCapacity(final int[] existing, final int required) {
      if (required < 0 || required > MAX_CAPACITY) {
         throw new IllegalArgumentException("required tint row capacity must be within [0, "
            + MAX_CAPACITY + "]: " + required);
      }
      if (existing != null && existing.length >= required) {
         return existing;
      }

      int oldCapacity = existing == null ? 0 : existing.length;
      int doubledCapacity = oldCapacity == 0 ? MIN_CAPACITY : Math.min(MAX_CAPACITY, oldCapacity << 1);
      int newCapacity = Math.min(MAX_CAPACITY, Math.max(required, doubledCapacity));
      return existing == null ? new int[newCapacity] : Arrays.copyOf(existing, newCapacity);
   }
}
