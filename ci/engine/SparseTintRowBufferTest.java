package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;

public final class SparseTintRowBufferTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static void checkRejected(final int required) {
        boolean rejected = false;
        try {
            SparseTintRowBuffer.ensureCapacity(null, required);
        } catch (IllegalArgumentException expected) {
            rejected = true;
        }
        check(rejected, "invalid row capacity must be rejected: " + required);
    }

    public static void main(final String[] args) {
        int[] row = SparseTintRowBuffer.ensureCapacity(null, 10);
        check(row.length >= 10 && row.length <= 16, "initial row should use a small geometric capacity");
        for (int i = 0; i < 10; ++i) {
            row[i] = 0x120000 + i;
        }

        final int[] reused = SparseTintRowBuffer.ensureCapacity(row, 7);
        check(reused == row, "a smaller subsequent row must reuse the same array");
        check(reused[0] == 0x120000 && reused[6] == 0x120006, "reuse must preserve prior active prefix data");

        final int oldCapacity = row.length;
        final int[] grown = SparseTintRowBuffer.ensureCapacity(row, oldCapacity + 1);
        check(grown != row, "a larger row must grow the backing array");
        check(grown.length >= oldCapacity + 1 && grown.length <= oldCapacity * 2,
                "growth must be geometric and cover the requested capacity");
        for (int i = 0; i < 10; ++i) {
            check(grown[i] == row[i], "growth must preserve the existing prefix");
        }

        int[] maxRow = null;
        for (int count : new int[] {1, 4, 16, 17, 128, 1024, 4097, 5832}) {
            maxRow = SparseTintRowBuffer.ensureCapacity(maxRow, count);
            check(maxRow.length >= count && maxRow.length <= 5832,
                    "capacity must remain bounded by the 18-cube");
        }
        check(SparseTintRowBuffer.ensureCapacity(maxRow, 0) == maxRow,
                "empty rows should retain an existing buffer without allocation");
        check(SparseTintRowBuffer.ensureCapacity(null, 0).length == 0,
                "empty rows without prior storage should remain allocation-free-sized");

        checkRejected(-1);
        checkRejected(5833);

        // A capacity-backed sparse row must serialize only its active prefix.
        final byte[] mask = new byte[(5832 + 7) >>> 3];
        mask[0] = 0b00000101;
        mask[1] = 0b00000010;
        final int[] capacityRow = new int[] {11, 22, 33, 0x7F7F7F7F, 0x6E6E6E6E};
        final ByteBuffer out = ByteBuffer.allocate(3 * Integer.BYTES).order(ByteOrder.LITTLE_ENDIAN);
        TintMaskValueWriter.writePresentValues(out, mask, capacityRow, 3, true, 5832);
        out.flip();
        check(out.getInt() == 11 && out.getInt() == 22 && out.getInt() == 33,
                "writer must serialize exactly the active sparse prefix");
        check(!out.hasRemaining(), "stale capacity tail must not enter the encoded payload");

        boolean countMismatchRejected = false;
        try {
            TintMaskValueWriter.writePresentValues(ByteBuffer.allocate(2 * Integer.BYTES),
                    mask, capacityRow, 2, true, 5832);
        } catch (IllegalArgumentException expected) {
            countMismatchRejected = true;
        }
        check(countMismatchRejected, "active prefix count must match the number of mask bits");

        final int[] emptyRetained = SparseTintRowBuffer.ensureCapacity(capacityRow, 0);
        check(emptyRetained == capacityRow, "zero-count builds retain existing storage");

        System.out.println("SparseTintRowBufferTest PASS reuse=true growth=true activePrefix=true maxCells=5832");
    }
}
