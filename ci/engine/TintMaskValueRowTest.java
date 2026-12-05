package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;
import java.util.Random;

public final class TintMaskValueRowTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static int count(final byte[] mask, final int cells) {
        int total = 0;
        for (int cell = 0; cell < cells; ++cell) {
            if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
                ++total;
            }
        }
        return total;
    }

    private static byte[] encodeValues(final byte[] mask, final int cells, final int[] byCell) {
        final int valueCount = count(mask, cells);
        final ByteBuffer out = ByteBuffer.allocate(valueCount * Integer.BYTES).order(ByteOrder.LITTLE_ENDIAN);
        for (int cell = 0; cell < cells; ++cell) {
            if ((mask[cell >>> 3] & (1 << (cell & 7))) != 0) {
                out.putInt(byCell[cell]);
            }
        }
        return out.array();
    }

    private static void compare(final byte[] mask, final int cells, final String label) {
        final int valueCount = count(mask, cells);
        final int[] sourceValues = new int[cells];
        for (int i = 0; i < cells; ++i) {
            sourceValues[i] = 0x12000000 ^ (i * 0x010101);
        }

        final byte[] bytes = encodeValues(mask, cells, sourceValues);
        final ByteBuffer compactIn = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
        final TintMaskValueRow compact = TintMaskValueRow.readPresentValues(compactIn, mask, valueCount, cells);
        final ByteBuffer denseIn = ByteBuffer.wrap(bytes).order(ByteOrder.LITTLE_ENDIAN);
        final int[] dense = new int[cells];
        TintMaskValueReader.readPresentValues(denseIn, mask, dense, valueCount, cells);

        check(compactIn.position() == bytes.length && denseIn.position() == bytes.length,
                label + ": decoder must consume exactly the active values");
        for (int cell = 0; cell < cells; ++cell) {
            check(compact.get(cell) == dense[cell],
                    label + ": mismatch at cell " + cell + " count=" + valueCount);
        }
        check(compact.get(-1) == -1 && compact.get(cells) == -1,
                label + ": out-of-range cells must return the absent sentinel");
        final boolean shouldBeDense = valueCount > (cells >>> 1);
        check(compact.isDense() == shouldBeDense, label + ": density threshold must select the expected representation");
        check(compact.storedValueCount() == (shouldBeDense ? cells : valueCount),
                label + ": stored values must match dense or compact representation");
        check(compact.prefixEntryCount() == (shouldBeDense || valueCount == 0 ? 0 : ((cells + 7) >>> 3) + 1),
                label + ": sparse rows must retain one prefix entry per mask byte plus a terminal count");
    }

    private static void expectBadCount(final byte[] mask, final int cells, final int count) {
        boolean rejected = false;
        try {
            TintMaskValueRow.readPresentValues(ByteBuffer.allocate(Math.max(0, count) * Integer.BYTES)
                    .order(ByteOrder.LITTLE_ENDIAN), mask, count, cells);
        } catch (IllegalArgumentException | IllegalStateException expected) {
            rejected = true;
        }
        check(rejected, "invalid mask/count pair must be rejected");
    }

    public static void main(final String[] args) {
        final int productionCells = 18 * 18 * 18;
        compare(new byte[(productionCells + 7) >>> 3], productionCells, "empty");

        byte[] edge = new byte[(productionCells + 7) >>> 3];
        edge[0] = 1;
        edge[edge.length - 1] = (byte) 0x80;
        compare(edge, productionCells, "first-and-last");

        final Random random = new Random(0x71A7C0DEL);
        for (int densityPercent : new int[] {1, 2, 5, 10, 20, 40, 50, 51, 60, 75, 90, 100}) {
            byte[] mask = new byte[(productionCells + 7) >>> 3];
            for (int cell = 0; cell < productionCells; ++cell) {
                if (random.nextInt(100) < densityPercent) {
                    mask[cell >>> 3] |= (byte) (1 << (cell & 7));
                }
            }
            compare(mask, productionCells, "density-" + densityPercent);
        }

        // Partial final byte: padding bits are ignored in the rank table and payload.
        byte[] partial = {(byte) 0xFF, (byte) 0xFF, (byte) 0xFF};
        compare(partial, 19, "partial-tail");

        // Malformed count pairs are rejected in both directions.
        byte[] mismatch = new byte[(productionCells + 7) >>> 3];
        mismatch[0] = 0b00000101;
        expectBadCount(mismatch, productionCells, 1);
        expectBadCount(mismatch, productionCells, 3);
        expectBadCount(new byte[(productionCells + 7) >>> 3], productionCells, 1);

        // Ensure values remain in the same LSB-first order used by the wire format.
        byte[] orderMask = new byte[2];
        orderMask[0] = (byte) 0b10010101;
        orderMask[1] = (byte) 0b00000011;
        final int orderCells = 10;
        final int[] orderValues = new int[orderCells];
        for (int i = 0; i < orderCells; ++i) {
            orderValues[i] = 1000 + i;
        }
        final byte[] orderBytes = encodeValues(orderMask, orderCells, orderValues);
        final TintMaskValueRow orderRow = TintMaskValueRow.readPresentValues(
                ByteBuffer.wrap(orderBytes).order(ByteOrder.LITTLE_ENDIAN), orderMask, 6, orderCells);
        for (int cell = 0; cell < orderCells; ++cell) {
            final boolean present = (orderMask[cell >>> 3] & (1 << (cell & 7))) != 0;
            final int expected = present ? orderValues[cell] : -1;
            final int actual = orderRow.get(cell);
            check(actual == expected,
                    "set-bit rank must preserve ascending cell order at " + cell
                    + "; expected=" + expected + " actual=" + actual);
        }

        System.out.println("TintMaskValueRowTest PASS productionCells=" + productionCells
                + " densities=12 sparseCompact=true denseDirect=true rankEquivalent=true countValidation=true");
    }
}
