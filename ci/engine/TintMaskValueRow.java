package net.lax1dude.eaglercraft.v1_8.mesh;

import java.nio.ByteBuffer;

/**
 * Random-access tint row decoded from the sparse mask/value wire representation.
 *
 * Sparse rows retain only present values plus one short prefix count per mask byte.
 * Dense rows retain the existing direct-index representation to keep hot lookups cheap.
 */
public final class TintMaskValueRow {
    private static final int[] EMPTY_VALUES = new int[0];

    private final int[] values;
    private final byte[] mask;
    private final short[] prefixCounts;
    private final int cellCount;

    private TintMaskValueRow(final int[] values, final byte[] mask,
            final short[] prefixCounts, final int cellCount) {
        this.values = values;
        this.mask = mask;
        this.prefixCounts = prefixCounts;
        this.cellCount = cellCount;
    }

    public static TintMaskValueRow readPresentValues(final ByteBuffer in, final byte[] mask,
            final int valueCount, final int tintCellCount) {
        if (in == null || mask == null || tintCellCount < 0
                || valueCount < 0 || valueCount > tintCellCount) {
            throw new IllegalArgumentException("invalid tint row dimensions or value count");
        }

        final int requiredBytes = (tintCellCount + 7) >>> 3;
        if (mask.length < requiredBytes) {
            throw new IllegalArgumentException("tint mask is shorter than tintCellCount");
        }

        if (valueCount > (tintCellCount >>> 1)) {
            final int[] dense = new int[tintCellCount];
            TintMaskValueReader.readPresentValues(in, mask, dense, valueCount, tintCellCount);
            return new TintMaskValueRow(dense, null, null, tintCellCount);
        }

        if (valueCount == 0) {
            for (int i = 0; i < requiredBytes; ++i) {
                int bits = mask[i] & 0xFF;
                if (i == requiredBytes - 1 && (tintCellCount & 7) != 0) {
                    bits &= (1 << (tintCellCount & 7)) - 1;
                }
                if (bits != 0) {
                    throw new IllegalStateException("bad tint value count 0, mask contains present cells");
                }
            }
            return new TintMaskValueRow(EMPTY_VALUES, null, null, tintCellCount);
        }

        final int[] compact = new int[valueCount];
        final short[] prefixes = new short[requiredBytes + 1];
        int next = 0;
        for (int byteIndex = 0; byteIndex < requiredBytes; ++byteIndex) {
            prefixes[byteIndex] = (short) next;
            int bits = mask[byteIndex] & 0xFF;
            if (byteIndex == requiredBytes - 1 && (tintCellCount & 7) != 0) {
                bits &= (1 << (tintCellCount & 7)) - 1;
            }
            while (bits != 0) {
                if (next >= valueCount) {
                    throw new IllegalStateException("bad tint value count " + valueCount + ", mask contains more cells");
                }
                compact[next++] = in.getInt();
                bits &= bits - 1;
            }
        }
        prefixes[requiredBytes] = (short) next;
        if (next != valueCount) {
            throw new IllegalStateException("bad tint value count " + valueCount + ", mask has " + next);
        }
        return new TintMaskValueRow(compact, mask, prefixes, tintCellCount);
    }

    /** Returns -1 for cells absent from the mask or outside this row's domain. */
    public int get(final int cell) {
        if (cell < 0 || cell >= this.cellCount || this.values.length == 0) {
            return -1;
        }
        if (this.prefixCounts == null) {
            return this.values[cell];
        }

        final int byteIndex = cell >>> 3;
        final int bit = 1 << (cell & 7);
        final int maskByte = this.mask[byteIndex] & 0xFF;
        if ((maskByte & bit) == 0) {
            return -1;
        }
        final int valueIndex = (this.prefixCounts[byteIndex] & 0xFFFF)
                + Integer.bitCount(maskByte & (bit - 1));
        return this.values[valueIndex];
    }

    boolean isDense() {
        return this.prefixCounts == null && this.values.length == this.cellCount && this.cellCount != 0;
    }

    int storedValueCount() {
        return this.values.length;
    }

    int prefixEntryCount() {
        return this.prefixCounts == null ? 0 : this.prefixCounts.length;
    }
}
