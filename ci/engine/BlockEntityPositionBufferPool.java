package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.ArrayDeque;

/**
 * Bounded pool for block-entity candidate coordinates retained by CompileTask
 * until the asynchronous mesh worker finishes or the task is cancelled.
 *
 * Capacity is bucketed geometrically (4..256) so acquire probes at most seven
 * fixed buckets instead of scanning every retained array.
 */
public final class BlockEntityPositionBufferPool {
    private static final int MAX_ACTIVE_POSITIONS = 16 * 16 * 16;
    private static final int MAX_RETAINED_CAPACITY = 256;
    private static final int MAX_POOL_ENTRIES = 64;
    private static final int[] CAPACITIES = {4, 8, 16, 32, 64, 128, 256};
    private static final Object LOCK = new Object();
    private static final ArrayDeque<long[]>[] BUCKETS = createBuckets();
    private static int pooledEntries;

    private BlockEntityPositionBufferPool() {
    }

    @SuppressWarnings("unchecked")
    private static ArrayDeque<long[]>[] createBuckets() {
        final ArrayDeque<long[]>[] buckets =
                (ArrayDeque<long[]>[]) new ArrayDeque<?>[CAPACITIES.length];
        for (int i = 0; i < buckets.length; ++i) {
            buckets[i] = new ArrayDeque<>();
        }
        return buckets;
    }

    public static long[] acquire(final int required) {
        if (required < 0 || required > MAX_ACTIVE_POSITIONS) {
            throw new IllegalArgumentException("block-entity position count is outside the center section");
        }
        if (required == 0) {
            return null;
        }

        final int firstBucket = bucketForRequired(required);
        if (firstBucket < 0) {
            return new long[required];
        }

        synchronized (LOCK) {
            for (int bucket = firstBucket; bucket < BUCKETS.length; ++bucket) {
                final long[] candidate = BUCKETS[bucket].pollFirst();
                if (candidate != null) {
                    --pooledEntries;
                    return candidate;
                }
            }
        }

        return new long[CAPACITIES[firstBucket]];
    }

    public static void release(final long[] buffer) {
        if (buffer == null || buffer.length == 0 || buffer.length > MAX_RETAINED_CAPACITY) {
            return;
        }

        final int bucket = bucketForCapacity(buffer.length);
        if (bucket < 0) {
            return;
        }

        synchronized (LOCK) {
            if (pooledEntries < MAX_POOL_ENTRIES) {
                BUCKETS[bucket].addFirst(buffer);
                ++pooledEntries;
            }
        }
    }

    private static int bucketForRequired(final int required) {
        for (int i = 0; i < CAPACITIES.length; ++i) {
            if (required <= CAPACITIES[i]) {
                return i;
            }
        }
        return -1;
    }

    private static int bucketForCapacity(final int capacity) {
        for (int i = 0; i < CAPACITIES.length; ++i) {
            if (capacity == CAPACITIES[i]) {
                return i;
            }
        }
        return -1;
    }

    static void clear() {
        synchronized (LOCK) {
            for (ArrayDeque<long[]> bucket : BUCKETS) {
                bucket.clear();
            }
            pooledEntries = 0;
        }
    }

    static int pooledArrayCount() {
        synchronized (LOCK) {
            return pooledEntries;
        }
    }

    static int bucketCount() {
        return BUCKETS.length;
    }

    static int bucketCapacity(final int bucket) {
        return CAPACITIES[bucket];
    }
}
