package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;

import net.minecraft.world.level.ColorResolver;

public final class TintResolverRowCacheTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static TintMaskValueRow row(final int first, final int second) {
        final byte[] mask = {3};
        final ByteBuffer bytes = ByteBuffer.allocate(2 * Integer.BYTES).order(ByteOrder.LITTLE_ENDIAN);
        bytes.putInt(first).putInt(second).flip();
        return TintMaskValueRow.readPresentValues(bytes, mask, 2, 2);
    }

    public static void main(final String[] args) {
        final ColorResolver grass = new ColorResolver() {};
        final ColorResolver foliage = new ColorResolver() {};
        final ColorResolver dryFoliage = new ColorResolver() {};
        final ColorResolver water = new ColorResolver() {};
        final ColorResolver unknown = new ColorResolver() {};
        final ColorResolver[] resolvers = {grass, foliage, dryFoliage, water};
        final TintMaskValueRow[] rows = {
                row(11, 12), row(21, 22), row(31, 32), row(41, 42)
        };
        final TintResolverRowCache cache = new TintResolverRowCache();

        check(cache.lookup(grass, resolvers, rows) == 0, "grass row");
        check(cache.lastValues == rows[0] && cache.lastValues.get(1) == 12,
                "grass tint row view must be cached by identity");
        for (int i = 0; i < 10_000; ++i) {
            check(cache.lookup(grass, resolvers, rows) == 0, "repeated grass identity");
            check(cache.lastValues == rows[0], "repeated grass row-view identity");
        }

        check(cache.lookup(foliage, resolvers, rows) == 1, "foliage row after identity switch");
        check(cache.lastValues == rows[1] && cache.lastValues.get(0) == 21,
                "foliage row view must refresh on resolver switch");
        for (int i = 0; i < 10_000; ++i) {
            check(cache.lookup(foliage, resolvers, rows) == 1, "repeated foliage identity");
            check(cache.lastValues == rows[1], "repeated foliage row-view identity");
        }

        check(cache.lookup(dryFoliage, resolvers, rows) == 2, "dry foliage row");
        check(cache.lastValues == rows[2], "dry foliage row-view identity");
        check(cache.lookup(water, resolvers, rows) == 3, "water row");
        check(cache.lastValues == rows[3], "water row-view identity");

        check(cache.lookup(unknown, resolvers, rows) == -1, "unknown resolver");
        check(cache.lastValues == null, "unknown resolver must not retain a row view");
        for (int i = 0; i < 10_000; ++i) {
            check(cache.lookup(unknown, resolvers, rows) == -1, "repeated unknown identity");
            check(cache.lastValues == null, "unknown row view remains null");
        }

        check(cache.lookup(grass, resolvers, rows) == 0, "return to prior resolver identity");
        check(cache.lastValues == rows[0], "return to prior tint row view");
        cache.reset();
        check(cache.lastValues == null, "reset releases cached tint-row reference");
        check(cache.lookup(water, resolvers, rows) == 3, "reset does not change row mapping");
        check(cache.lastValues == rows[3], "water view is rebound after reset");
        cache.reset();
        check(cache.lookup(null, resolvers, rows) == -1, "null remains an unknown resolver after reset");
        check(cache.lastValues == null, "null resolver does not bind a row view");

        System.out.println("TintResolverRowCacheTest PASS knownRows=4 unknownRows=-1 rowViewCached=true reset=true");
    }
}
