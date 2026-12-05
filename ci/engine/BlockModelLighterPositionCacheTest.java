package net.minecraft.client.renderer.block;

import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Random;

public final class BlockModelLighterPositionCacheTest {
    private static final int LIMIT = 100;

    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void putReference(final LinkedHashMap<Long, Integer> cache,
            final long key, final int value) {
        if (!cache.containsKey(key) && cache.size() == LIMIT) {
            cache.remove(cache.keySet().iterator().next());
        }
        cache.put(key, value);
    }

    private static void putReference(final LinkedHashMap<Long, Float> cache,
            final long key, final float value) {
        if (!cache.containsKey(key) && cache.size() == LIMIT) {
            cache.remove(cache.keySet().iterator().next());
        }
        cache.put(key, value);
    }

    private static void compare(final BlockModelLighterPositionCache actual,
            final Map<Long, Integer> packed, final Map<Long, Float> shade,
            final long key, final String context) {
        final Integer expectedPacked = packed.get(key);
        final int actualPacked = actual.getPackedBrightness(key);
        check(actualPacked == (expectedPacked == null
                ? BlockModelLighterPositionCache.MISSING_PACKED_BRIGHTNESS : expectedPacked),
                context + ": packed brightness mismatch for " + key);

        final Float expectedShade = shade.get(key);
        final float actualShade = actual.getShadeBrightness(key);
        if (expectedShade == null) {
            check(Float.isNaN(actualShade), context + ": expected shade miss for " + key);
        } else {
            check(Float.floatToIntBits(actualShade) == Float.floatToIntBits(expectedShade),
                    context + ": shade mismatch for " + key);
        }
    }

    public static void main(final String[] args) {
        final BlockModelLighterPositionCache actual = new BlockModelLighterPositionCache();
        final LinkedHashMap<Long, Integer> packed = new LinkedHashMap<>();
        final LinkedHashMap<Long, Float> shade = new LinkedHashMap<>();

        // The two independent 100-entry windows may cover 200 distinct positions.
        for (int i = 0; i < LIMIT; ++i) {
            actual.putPackedBrightness(i, 0x100000 + i);
            putReference(packed, (long) i, 0x100000 + i);
            actual.putShadeBrightness(10_000L + i, i / 100.0F);
            putReference(shade, 10_000L + i, i / 100.0F);
        }
        check(actual.packedSize() == LIMIT && actual.shadeSize() == LIMIT,
                "each value type must retain an independent 100-entry window");
        check(actual.occupiedKeyCount() == 200,
                "the unified table must retain the union of two disjoint 100-entry windows");
        for (int i = 0; i < LIMIT; ++i) {
            compare(actual, packed, shade, i, "independent-packed");
            compare(actual, packed, shade, 10_000L + i, "independent-shade");
        }

        // Updating an existing key must not refresh FIFO insertion order.
        actual.putPackedBrightness(0L, 0x123456);
        putReference(packed, 0L, 0x123456);
        actual.putPackedBrightness(100L, 0x100064);
        putReference(packed, 100L, 0x100064);
        compare(actual, packed, shade, 0L, "updated-oldest-is-evicted");
        check(actual.getPackedBrightness(0L) == BlockModelLighterPositionCache.MISSING_PACKED_BRIGHTNESS,
                "updating an old entry must not protect it from FIFO eviction");
        compare(actual, packed, shade, 100L, "newest-packed-entry");

        // A packed-only entry must not inherit shade from an unrelated key.
        actual.putPackedBrightness(30_000L, 77);
        putReference(packed, 30_000L, 77);
        compare(actual, packed, shade, 30_000L, "packed-only-position");
        check(Float.isNaN(actual.getShadeBrightness(30_000L)),
                "packed-only entry must not pretend to have a shade value");

        // Once the same key also has shade, evict its shade value independently.
        actual.putShadeBrightness(30_000L, 0.5F);
        putReference(shade, 30_000L, 0.5F);
        for (int i = 0; i < LIMIT; ++i) {
            actual.putShadeBrightness(40_000L + i, i / 200.0F);
            putReference(shade, 40_000L + i, i / 200.0F);
        }
        compare(actual, packed, shade, 30_000L, "packed-entry-survives-shade-window");
        check(actual.getPackedBrightness(30_000L) == 77,
                "shade FIFO eviction must not remove packed brightness at the same key");

        // Force three distinct keys into the same initial bucket and exercise tombstones.
        actual.clear();
        packed.clear();
        shade.clear();
        long first = 0L, second = 0L, third = 0L;
        boolean haveFirst = false, haveSecond = false, haveThird = false;
        for (long key = 0; key < 2_000_000L && !haveThird; ++key) {
            final int slot = BlockModelLighterPositionCache.initialSlot(key);
            if (!haveFirst) {
                first = key;
                haveFirst = true;
            } else if (slot == BlockModelLighterPositionCache.initialSlot(first)) {
                if (!haveSecond) {
                    second = key;
                    haveSecond = true;
                } else {
                    third = key;
                    haveThird = true;
                }
            }
        }
        check(haveThird, "test must find three colliding keys");
        actual.putPackedBrightness(first, 1);
        actual.putPackedBrightness(second, 2);
        actual.putPackedBrightness(third, 3);
        check(actual.getPackedBrightness(first) == 1
                && actual.getPackedBrightness(second) == 2
                && actual.getPackedBrightness(third) == 3,
                "linear probing must resolve collision clusters");
        actual.putShadeBrightness(first, 0.25F);
        for (int i = 0; i < LIMIT - 3; ++i) {
            actual.putPackedBrightness(100_000L + i, i);
        }
        actual.putPackedBrightness(100_999L, 999);
        check(Float.floatToIntBits(actual.getShadeBrightness(first)) == Float.floatToIntBits(0.25F),
                "evicting a packed value must preserve a shade value at the same key");
        check(actual.getPackedBrightness(second) == 2 && actual.getPackedBrightness(third) == 3,
                "deleting a collision-chain entry must not hide later entries");
        actual.putPackedBrightness(222_222L, 22);
        check(actual.getPackedBrightness(222_222L) == 22,
                "new insertions must safely reuse tombstone slots");

        // Differential test against the old independent FIFO map semantics.
        actual.clear();
        packed.clear();
        shade.clear();
        final Random random = new Random(0xB10C11A7L);
        long operations = 0;
        for (int i = 0; i < 250_000; ++i) {
            final long key;
            switch (i & 7) {
                case 0 -> key = random.nextLong();
                case 1 -> key = ((long) random.nextInt(1 << 20) - (1 << 19)) << 20
                        | (random.nextInt(1 << 20) & 0xFFFFF);
                default -> key = random.nextInt(384) - 128;
            }
            switch (random.nextInt(6)) {
                case 0, 1 -> {
                    final int value = random.nextInt(0xFFFFFF);
                    actual.putPackedBrightness(key, value);
                    putReference(packed, key, value);
                }
                case 2, 3 -> {
                    final float value = random.nextFloat();
                    actual.putShadeBrightness(key, value);
                    putReference(shade, key, value);
                }
                case 4 -> compare(actual, packed, shade, key, "random-packed");
                default -> compare(actual, packed, shade, key, "random-shade");
            }
            ++operations;
        }
        check(operations == 250_000, "random differential sequence must run to completion");

        actual.clear();
        check(actual.packedSize() == 0 && actual.shadeSize() == 0 && actual.occupiedKeyCount() == 0,
                "clear must release every cached key and both FIFO windows");
        check(actual.getPackedBrightness(0L) == BlockModelLighterPositionCache.MISSING_PACKED_BRIGHTNESS,
                "clear must invalidate packed values");
        check(Float.isNaN(actual.getShadeBrightness(0L)),
                "clear must invalidate shade values");

        System.out.println("BlockModelLighterPositionCacheTest PASS operations=" + operations
                + " independentFifo=true unifiedKeys=true collisions=true tombstones=true clear=true");
    }
}
