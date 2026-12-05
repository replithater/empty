package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Random;

public final class TintMaskCounterTest {
	private static final int CELLS = 5832;
	private static final int MASK_BYTES = (CELLS + 7) >>> 3;
	private static final int ROWS = 4;

	private static void check(final boolean condition, final String message) {
		if (!condition) {
			throw new AssertionError(message);
		}
	}

	private static boolean referenceMark(final byte[] mask, final int cell) {
		final int byteIndex = cell >>> 3;
		final int bit = 1 << (cell & 7);
		final int previous = mask[byteIndex] & 0xFF;
		mask[byteIndex] = (byte) (previous | bit);
		return (previous & bit) == 0;
	}

	private static int population(final byte[] mask) {
		int count = 0;
		for (int i = 0; i < mask.length; ++i) {
			count += Integer.bitCount(mask[i] & 0xFF);
		}
		return count;
	}

	public static void main(final String[] args) {
		final byte[][] actual = new byte[ROWS][MASK_BYTES];
		final byte[][] expected = new byte[ROWS][MASK_BYTES];
		final int[] actualCounts = new int[ROWS];
		final int[] expectedCounts = new int[ROWS];

		for (int row = 0; row < ROWS; ++row) {
			for (int cell = 0; cell < CELLS; ++cell) {
				final int selector = (cell * 31 + row * 17) % 29;
				final boolean selected = selector < (row + 1) * 3;
				if (selected) {
					final boolean actualNew = TintMaskCounter.mark(actual[row], cell);
					final boolean expectedNew = referenceMark(expected[row], cell);
					check(actualNew == expectedNew, "deterministic mark result differs at row " + row + ", cell " + cell);
					if (actualNew) {
						++actualCounts[row];
					}
					if (expectedNew) {
						++expectedCounts[row];
					}
					check(!TintMaskCounter.mark(actual[row], cell), "repeated mark must not increment the population");
				}
			}
		}

		final Random random = new Random(0x38A11L);
		for (int attempt = 0; attempt < 250000; ++attempt) {
			final int row = random.nextInt(ROWS);
			final int cell = random.nextInt(CELLS);
			final boolean actualNew = TintMaskCounter.mark(actual[row], cell);
			final boolean expectedNew = referenceMark(expected[row], cell);
			check(actualNew == expectedNew, "random mark result differs at attempt " + attempt);
			if (actualNew) {
				++actualCounts[row];
			}
			if (expectedNew) {
				++expectedCounts[row];
			}
		}

		for (int row = 0; row < ROWS; ++row) {
			check(actualCounts[row] == expectedCounts[row], "incremental and reference counts differ for row " + row);
			check(actualCounts[row] == population(actual[row]), "incremental count differs from final mask population for row " + row);
			for (int i = 0; i < MASK_BYTES; ++i) {
				check(actual[row][i] == expected[row][i], "mask bytes differ for row " + row + ", byte " + i);
			}
			for (int cell = 0; cell < CELLS; ++cell) {
				final int bit = 1 << (cell & 7);
				if (((actual[row][cell >>> 3] & 0xFF) & bit) != 0) {
					check(!TintMaskCounter.mark(actual[row], cell), "existing bit must remain a duplicate");
				}
			}
		}

		final byte[] boundaries = new byte[MASK_BYTES];
		check(TintMaskCounter.mark(boundaries, 0), "first cell must be newly marked");
		check(TintMaskCounter.mark(boundaries, 7), "last bit of first byte must be newly marked");
		check(TintMaskCounter.mark(boundaries, 8), "first bit of second byte must be newly marked");
		check(TintMaskCounter.mark(boundaries, CELLS - 1), "last tint cell must be newly marked");
		check(population(boundaries) == 4, "boundary marks must set exactly four bits");

		System.out.println("TintMaskCounterTest PASS rows=4 cells=5832 repeatedAndRandomWrites=true exactCounts=true");
	}
}
