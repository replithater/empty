package net.lax1dude.eaglercraft.v1_8.mesh;

public final class CenterPaletteCellCursorTest {
    private CenterPaletteCellCursorTest() {
    }

    public static void main(final String[] args) {
        final int dimension = SectionSnapshot.VOLUME_DIM;
        final int centerDimension = dimension - 2;
        final int expectedCells = centerDimension * centerDimension * centerDimension;

        int checkedCells = 0;
        int first = -1;
        int last = -1;
        int zBase = CenterPaletteCellCursor.FIRST_CENTER_CELL_INDEX;

        for (int z = 1; z < dimension - 1; ++z) {
            int yBase = zBase;
            for (int y = 1; y < dimension - 1; ++y) {
                int cell = yBase;
                for (int x = 1; x < dimension - 1; ++x) {
                    int reference = (x * dimension + y) * dimension + z;
                    if (cell != reference) {
                        throw new AssertionError("cursor mismatch at x=" + x + ", y=" + y + ", z=" + z
                                + ": expected=" + reference + ", actual=" + cell);
                    }
                    if (checkedCells == 0) {
                        first = cell;
                    }
                    last = cell;
                    ++checkedCells;
                    cell += CenterPaletteCellCursor.X_STRIDE;
                }
                yBase += CenterPaletteCellCursor.Y_STRIDE;
            }
            zBase += CenterPaletteCellCursor.Z_STRIDE;
        }

        if (checkedCells != expectedCells) {
            throw new AssertionError("expected " + expectedCells + " center cells, checked " + checkedCells);
        }
        if (first != (1 * dimension + 1) * dimension + 1) {
            throw new AssertionError("wrong first center cell: " + first);
        }
        if (last != ((dimension - 2) * dimension + (dimension - 2)) * dimension + (dimension - 2)) {
            throw new AssertionError("wrong last center cell: " + last);
        }

        System.out.println("CenterPaletteCellCursorTest PASS cells=" + checkedCells
                + " first=" + first + " last=" + last + " xStride=" + CenterPaletteCellCursor.X_STRIDE
                + " yStride=" + CenterPaletteCellCursor.Y_STRIDE + " zStride=" + CenterPaletteCellCursor.Z_STRIDE
                + " referenceEquivalent=true");
    }
}
