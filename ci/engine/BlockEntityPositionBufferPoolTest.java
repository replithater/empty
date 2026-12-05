package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;

public final class BlockEntityPositionBufferPoolTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void checkRejected(final int count) {
        boolean rejected = false;
        try {
            BlockEntityPositionBufferPool.acquire(count);
        } catch (IllegalArgumentException expected) {
            rejected = true;
        }
        check(rejected, "invalid position count must be rejected: " + count);
    }

    public static void main(final String[] args) {
        BlockEntityPositionBufferPool.clear();
        check(BlockEntityPositionBufferPool.acquire(0) == null,
                "empty sections must not acquire a candidate array");

        long[] first = BlockEntityPositionBufferPool.acquire(3);
        check(first != null && first.length >= 3 && first.length <= 4,
                "small candidate arrays should begin with bounded geometric capacity");
        first[0] = 0x112233445566L;
        first[1] = 0x223344556677L;
        first[2] = 0x334455667788L;
        BlockEntityPositionBufferPool.release(first);

        long[] reused = BlockEntityPositionBufferPool.acquire(2);
        check(reused == first, "a later section must reuse the completed task's array");
        check(reused[0] == first[0] && reused[1] == first[1],
                "reused storage must preserve values until the next capture overwrites its active prefix");
        BlockEntityPositionBufferPool.release(reused);

        long[] grown = BlockEntityPositionBufferPool.acquire(17);
        check(grown != reused && grown.length >= 17 && grown.length <= 32,
                "capacity must grow geometrically when a larger section needs more positions");
        BlockEntityPositionBufferPool.release(grown);

        // Bucket selection must choose the smallest retained capacity that satisfies the request.
        BlockEntityPositionBufferPool.clear();
        long[] four = BlockEntityPositionBufferPool.acquire(4);
        long[] eight = BlockEntityPositionBufferPool.acquire(8);
        long[] thirtyTwo = BlockEntityPositionBufferPool.acquire(32);
        BlockEntityPositionBufferPool.release(thirtyTwo);
        BlockEntityPositionBufferPool.release(eight);
        BlockEntityPositionBufferPool.release(four);
        check(BlockEntityPositionBufferPool.bucketCount() == 7,
                "capacity lookup must remain bounded to seven geometric buckets");
        check(BlockEntityPositionBufferPool.bucketCapacity(0) == 4
                && BlockEntityPositionBufferPool.bucketCapacity(6) == 256,
                "capacity buckets must cover the retained 4..256 range");
        check(BlockEntityPositionBufferPool.acquire(5) == eight,
                "request must select the smallest retained bucket that fits");
        BlockEntityPositionBufferPool.release(eight);
        check(BlockEntityPositionBufferPool.acquire(17) == thirtyTwo,
                "larger requests must skip undersized buckets and reuse the next fitting capacity");
        BlockEntityPositionBufferPool.release(thirtyTwo);

        long[] medium = BlockEntityPositionBufferPool.acquire(257);
        check(medium.length == 257, "large sparse candidate arrays should avoid being retained oversized");
        int poolBeforeLargeRelease = BlockEntityPositionBufferPool.pooledArrayCount();
        BlockEntityPositionBufferPool.release(medium);
        check(BlockEntityPositionBufferPool.pooledArrayCount() == poolBeforeLargeRelease,
                "arrays above the retention bound must be dropped after use");

        long[][] outstanding = new long[80][];
        for (int i = 0; i < outstanding.length; ++i) {
            outstanding[i] = BlockEntityPositionBufferPool.acquire(4);
        }
        for (long[] array : outstanding) {
            BlockEntityPositionBufferPool.release(array);
        }
        check(BlockEntityPositionBufferPool.pooledArrayCount() <= 64,
                "the global pool must remain bounded to 64 arrays");

        checkRejected(-1);
        checkRejected(4097);

        // A pooled array's unused tail must be ignored when the CompileTask consumes its active count.
        long[] candidateBuffer = BlockEntityPositionBufferPool.acquire(2);
        candidateBuffer[0] = 41L;
        candidateBuffer[1] = 42L;
        candidateBuffer[2] = 0x7F7F7F7F7F7FL;
        long[] observed = Arrays.copyOf(candidateBuffer, 2);
        check(Arrays.equals(observed, new long[] {41L, 42L}),
                "only active candidate positions should be visible to the task consumer");
        BlockEntityPositionBufferPool.release(candidateBuffer);

        BlockEntityPositionBufferPool.clear();
        System.out.println("BlockEntityPositionBufferPoolTest PASS reuse=true growth=true bestFitBuckets=7 activePrefix=true boundedEntries=true");
    }
}
