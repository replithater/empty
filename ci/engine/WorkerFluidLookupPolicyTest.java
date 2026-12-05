package net.lax1dude.eaglercraft.v1_8.mesh;

public final class WorkerFluidLookupPolicyTest {
    private static void check(final boolean condition, final String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    public static void main(final String[] args) {
        int centerFastPath = 0;
        int neighborFallback = 0;
        int volumeCells = 0;
        for (int x = 0; x < 18; ++x) {
            for (int y = 0; y < 18; ++y) {
                for (int z = 0; z < 18; ++z) {
                    boolean center = WorkerFluidLookupPolicy.isPrecheckedFluidlessCenterCell(x, y, z);
                    if (center) {
                        ++centerFastPath;
                        check(x >= 1 && x <= 16 && y >= 1 && y <= 16 && z >= 1 && z <= 16,
                            "fast path must remain inside the prechecked center 16-cube");
                    } else {
                        ++neighborFallback;
                        check(x == 0 || x == 17 || y == 0 || y == 17 || z == 0 || z == 17,
                            "every captured neighbor-border cell must retain state-based fluid lookup");
                    }
                    ++volumeCells;
                }
            }
        }

        check(volumeCells == 5832, "captured volume must cover exactly 18 cubed cells");
        check(centerFastPath == 4096, "fast path must cover exactly the fluidless center 16 cubed cells");
        check(neighborFallback == 1736, "all 1,736 neighbor-border cells must retain the fallback");
        for (int[] outside : new int[][] {
            {-1, 1, 1}, {18, 1, 1}, {1, -1, 1}, {1, 18, 1}, {1, 1, -1}, {1, 1, 18}
        }) {
            check(!WorkerFluidLookupPolicy.isPrecheckedFluidlessCenterCell(outside[0], outside[1], outside[2]),
                "coordinates outside the captured volume must not be treated as center cells");
        }
        System.out.println("WorkerFluidLookupPolicyTest PASS centerCells=" + centerFastPath
            + " neighborFallbackCells=" + neighborFallback + " totalVolume=" + volumeCells);
    }
}
