package net.lax1dude.eaglercraft.v1_8.mesh;

/** Center-section fluid lookups can use the pre-dispatch fluidless guarantee. */
public final class WorkerFluidLookupPolicy {
    private WorkerFluidLookupPolicy() {
    }

    /** Coordinates are relative to the minimum corner of the captured 18-cube. */
    public static boolean isPrecheckedFluidlessCenterCell(final int x, final int y, final int z) {
        return x > 0 && x < 17 && y > 0 && y < 17 && z > 0 && z < 17;
    }
}
