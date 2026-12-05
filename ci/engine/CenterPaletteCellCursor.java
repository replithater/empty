package net.lax1dude.eaglercraft.v1_8.mesh;

/**
 * Precomputed strides for traversing the center 16-cube in the order used by SectionCompiler:
 * X is the innermost loop, then Y, then Z. The snapshot volume is X-major with Z contiguous.
 */
public final class CenterPaletteCellCursor {
    public static final int FIRST_CENTER_CELL_INDEX =
            SectionSnapshot.VOLUME_DIM * SectionSnapshot.VOLUME_DIM + SectionSnapshot.VOLUME_DIM + 1;
    public static final int X_STRIDE = SectionSnapshot.VOLUME_DIM * SectionSnapshot.VOLUME_DIM;
    public static final int Y_STRIDE = SectionSnapshot.VOLUME_DIM;
    public static final int Z_STRIDE = 1;

    private CenterPaletteCellCursor() {
    }
}
