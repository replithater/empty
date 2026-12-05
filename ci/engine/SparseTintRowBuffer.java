package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;

/** Grow-only reusable storage for one sparse tint resolver row. */
public final class SparseTintRowBuffer {
    private static final int MAX_CELLS = 18 * 18 * 18;
    private static final int INITIAL_CAPACITY = 16;

    private SparseTintRowBuffer() {
    }

    public static int[] ensureCapacity(final int[] existing, final int required) {
        if (required < 0 || required > MAX_CELLS) {
            throw new IllegalArgumentException("sparse tint row count is outside the tint volume");
        }
        if (required == 0 && existing == null) {
            return new int[0];
        }
        if (existing != null && existing.length >= required) {
            return existing;
        }
        final int oldCapacity = existing == null ? 0 : existing.length;
        final int doubled = oldCapacity == 0 ? INITIAL_CAPACITY
                : Math.min(MAX_CELLS, oldCapacity << 1);
        final int newCapacity = Math.max(required, doubled);
        return existing == null ? new int[newCapacity] : Arrays.copyOf(existing, newCapacity);
    }
}
