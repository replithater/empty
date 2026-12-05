package net.lax1dude.eaglercraft.v1_8.mesh;

public final class WorkerFluidLookupPolicyTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    public static void main(final String[] args) {
        final int[] sections = {-1000000, -4096, -1, 0, 1, 4096, 1000000};
        int centerCells = 0;
        int neighborFallbackCells = 0;
        int worldCoordinateComparisons = 0;
        int sectionVolumes = 0;

        for (int sectionX : sections) {
            for (int sectionY : sections) {
                for (int sectionZ : sections) {
                    final int volumeOriginX = (sectionX << 4) - 1;
                    final int volumeOriginY = (sectionY << 4) - 1;
                    final int volumeOriginZ = (sectionZ << 4) - 1;
                    final int centerMinX = volumeOriginX + 1;
                    final int centerMinY = volumeOriginY + 1;
                    final int centerMinZ = volumeOriginZ + 1;

                    for (int x = 0; x < 18; ++x) {
                        for (int y = 0; y < 18; ++y) {
                            for (int z = 0; z < 18; ++z) {
                                final int worldX = volumeOriginX + x;
                                final int worldY = volumeOriginY + y;
                                final int worldZ = volumeOriginZ + z;
                                final boolean expected = WorkerFluidLookupPolicy
                                        .isPrecheckedFluidlessCenterCell(x, y, z);
                                final boolean actual = WorkerFluidLookupPolicy.isPrecheckedFluidlessCenterPosition(
                                        worldX, worldY, worldZ, centerMinX, centerMinY, centerMinZ);
                                check(actual == expected,
                                        "world-bound predicate differs from 18-cube reference at section "
                                                + sectionX + "," + sectionY + "," + sectionZ + " cell "
                                                + x + "," + y + "," + z);
                                if (actual) {
                                    ++centerCells;
                                } else {
                                    ++neighborFallbackCells;
                                }
                                ++worldCoordinateComparisons;
                            }
                        }
                    }

                    final int[][] outside = {
                            {centerMinX - 1, centerMinY + 8, centerMinZ + 8},
                            {centerMinX + 16, centerMinY + 8, centerMinZ + 8},
                            {centerMinX + 8, centerMinY - 1, centerMinZ + 8},
                            {centerMinX + 8, centerMinY + 16, centerMinZ + 8},
                            {centerMinX + 8, centerMinY + 8, centerMinZ - 1},
                            {centerMinX + 8, centerMinY + 8, centerMinZ + 16}
                    };
                    for (int[] point : outside) {
                        check(!WorkerFluidLookupPolicy.isPrecheckedFluidlessCenterPosition(
                                        point[0], point[1], point[2], centerMinX, centerMinY, centerMinZ),
                                "neighbor-border coordinate was classified as center");
                    }
                    ++sectionVolumes;
                }
            }
        }

        check(sectionVolumes == 343, "test must cover all 7 cubed section origins");
        check(worldCoordinateComparisons == 2000376, "test must compare every cell in every section volume");
        check(centerCells == 1404928, "all 4,096 center cells per section must use the fast path");
        check(neighborFallbackCells == 595448, "all 1,736 border cells per section must retain fallback");

        System.out.println("WorkerFluidLookupPolicyTest PASS worldCoordinateComparisons=" + worldCoordinateComparisons
                + " sections=" + sectionVolumes + " centerCells=" + centerCells
                + " neighborFallbackCells=" + neighborFallbackCells);
    }
}
