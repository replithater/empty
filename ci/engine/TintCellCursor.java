package net.lax1dude.eaglercraft.v1_8.mesh;

/**
 * Incrementally decodes monotonically increasing flat indices in an 18x18x18 volume.
 * Tint-mask set bits are visited in ascending codec order, so coordinates can be carried
 * forward instead of dividing the flat index into X/Y/Z for every tinted cell.
 */
final class TintCellCursor {
   static final int DIMENSION = 18;
   static final int CELL_COUNT = DIMENSION * DIMENSION * DIMENSION;

   private int x;
   private int y;
   private int z;
   private int lastCell;

   void reset() {
      this.x = 0;
      this.y = 0;
      this.z = 0;
      this.lastCell = 0;
   }

   void advanceTo(final int targetCell) {
      if (targetCell < this.lastCell || targetCell < 0 || targetCell >= CELL_COUNT) {
         throw new IllegalArgumentException("tint cell indices must be monotonic and inside the 18-cube");
      }

      int delta = targetCell - this.lastCell;
      if (delta == 0) {
         return;
      }

      this.z += delta;
      if (this.z >= DIMENSION) {
         int yCarry = this.z / DIMENSION;
         this.z -= yCarry * DIMENSION;
         this.y += yCarry;
         if (this.y >= DIMENSION) {
            int xCarry = this.y / DIMENSION;
            this.y -= xCarry * DIMENSION;
            this.x += xCarry;
         }
      }
      this.lastCell = targetCell;
   }

   int x() {
      return this.x;
   }

   int y() {
      return this.y;
   }

   int z() {
      return this.z;
   }
}
