package net.minecraft.world.level.block.state;

public final class BlockState {
   private static int airChecks;
   private final int id;
   private final boolean air;

   public BlockState(int id, boolean air) {
      this.id = id;
      this.air = air;
   }

   public int testId() {
      return this.id;
   }

   public boolean isAir() {
      ++airChecks;
      return this.air;
   }

   public static void resetAirChecks() {
      airChecks = 0;
   }

   public static int airChecks() {
      return airChecks;
   }
}
