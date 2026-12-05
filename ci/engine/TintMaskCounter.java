package net.lax1dude.eaglercraft.v1_8.mesh;

/** Updates a sparse tint mask and reports whether the addressed cell was newly present. */
public final class TintMaskCounter {
	private TintMaskCounter() {
	}

	public static boolean mark(final byte[] mask, final int cell) {
		final int byteIndex = cell >>> 3;
		final int bit = 1 << (cell & 7);
		final int previous = mask[byteIndex] & 0xFF;
		if ((previous & bit) != 0) {
			return false;
		}
		mask[byteIndex] = (byte) (previous | bit);
		return true;
	}
}
