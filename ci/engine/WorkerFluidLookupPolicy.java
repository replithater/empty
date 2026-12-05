package net.lax1dude.eaglercraft.v1_8.mesh;

/** Coordinate policy for the prechecked fluidless worker section. */
public final class WorkerFluidLookupPolicy {
    private WorkerFluidLookupPolicy() {
    }

    /** Reference policy in captured 18-cube coordinates (used by the exhaustive test). */
    public static boolean isPrecheckedFluidlessCenterCell(final int x, final int y, final int z) {
        return x > 0 && x < 17 && y > 0 && y < 17 && z > 0 && z < 17;
    }

    /** World-coordinate equivalent of the same center 16-cube, with inclusive minimums. */
    public static boolean isPrecheckedFluidlessCenterPosition(final int x, final int y, final int z,
            final int centerMinX, final int centerMinY, final int centerMinZ) {
        return x >= centerMinX && x < centerMinX + 16
                && y >= centerMinY && y < centerMinY + 16
                && z >= centerMinZ && z < centerMinZ + 16;
    }
}
