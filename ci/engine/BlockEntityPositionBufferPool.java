package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.ArrayDeque;
import java.util.Iterator;

/**
 * Bounded pool for block-entity candidate coordinates retained by CompileTask
 * until the asynchronous mesh worker finishes or the task is cancelled.
 */
public final class BlockEntityPositionBufferPool {
    private static final int MAX_ACTIVE_POSITIONS = 16 * 16 * 16;
    private static final int MAX_RETAINED_CAPACITY = 256;
    private static final int MAX_POOL_ENTRIES = 64;
    private static final int INITIAL_CAPACITY = 4;
    private static final ArrayDeque<long[]> POOL = new ArrayDeque<>();

    private BlockEntityPositionBufferPool() {
    }

    static long[] acquire(final int required) {
        if (required < 0 || required > MAX_ACTIVE_POSITIONS) {
            throw new IllegalArgumentException("block-entity position count is outside the center section");
        }
        if (required == 0) {
            return null;
        }

        long[] best = null;
        synchronized (POOL) {
            Iterator<long[]> iterator = POOL.iterator();
            while (iterator.hasNext()) {
                long[] candidate = iterator.next();
                if (candidate.length >= required
                        && (best == null || candidate.length < best.length)) {
                    best = candidate;
                }
            }
            if (best != null) {
                POOL.removeFirstOccurrence(best);
            }
        }
        if (best != null) {
            return best;
        }

        if (required > MAX_RETAINED_CAPACITY) {
            return new long[required];
        }
        int capacity = INITIAL_CAPACITY;
        while (capacity < required) {
            capacity <<= 1;
        }
        return new long[capacity];
    }

    static void release(final long[] buffer) {
        if (buffer == null || buffer.length == 0 || buffer.length > MAX_RETAINED_CAPACITY) {
            return;
        }
        synchronized (POOL) {
            if (POOL.size() < MAX_POOL_ENTRIES) {
                POOL.addFirst(buffer);
            }
        }
    }

    static void clear() {
        synchronized (POOL) {
            POOL.clear();
        }
    }

    static int pooledArrayCount() {
        synchronized (POOL) {
            return POOL.size();
        }
    }
}
