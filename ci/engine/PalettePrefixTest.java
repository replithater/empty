import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

public final class PalettePrefixTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    private static byte[] encodePrefix(final int[] backing, final int activeCount) {
        if (activeCount < 0 || activeCount > backing.length) {
            throw new IllegalArgumentException("active palette count exceeds backing capacity");
        }
        final ByteBuffer out = ByteBuffer.allocate(Short.BYTES + activeCount * Integer.BYTES)
                .order(ByteOrder.LITTLE_ENDIAN);
        out.putShort((short) activeCount);
        for (int i = 0; i < activeCount; ++i) {
            out.putInt(backing[i]);
        }
        return out.array();
    }

    private static void checkRejected(final int[] backing, final int activeCount) {
        boolean rejected = false;
        try {
            encodePrefix(backing, activeCount);
        } catch (IllegalArgumentException expected) {
            rejected = true;
        }
        check(rejected, "invalid active palette count must be rejected: " + activeCount);
    }

    public static void main(final String[] args) {
        final int[] source = new int[64];
        for (int i = 0; i < source.length; ++i) {
            source[i] = 0x10000 + i * 37;
        }

        int encodedCases = 0;
        for (int activeCount : new int[] {0, 1, 2, 3, 7, 16, 31, 32, 63, 64}) {
            final int[] copied = Arrays.copyOf(source, activeCount);
            final byte[] reference = encodePrefix(copied, copied.length);
            final byte[] reused = encodePrefix(source, activeCount);
            check(Arrays.equals(reference, reused),
                    "reused palette backing array must encode the exact legacy prefix for count " + activeCount);

            final int[] poisonedTail = Arrays.copyOf(source, source.length);
            Arrays.fill(poisonedTail, activeCount, poisonedTail.length, 0x7F7F7F7F);
            check(Arrays.equals(reference, encodePrefix(poisonedTail, activeCount)),
                    "unused palette capacity must not affect payload bytes for count " + activeCount);
            ++encodedCases;
        }

        checkRejected(source, -1);
        checkRejected(source, source.length + 1);
        System.out.println("PalettePrefixTest PASS cases=" + encodedCases
                + " activePrefixExact=true staleTailExcluded=true invalidCountsRejected=true");
    }
}
