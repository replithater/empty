package net.minecraft.world.level.block.state;

public final class BlockState {
   private static int airChecks;
   private static int blockEntityChecks;
   private final int id;
   private final boolean air;
   private final boolean blockEntity;

   public BlockState(int id, boolean air) {
      this(id, air, false);
   }

   public BlockState(int id, boolean air, boolean blockEntity) {
      this.id = id;
      this.air = air;
      this.blockEntity = blockEntity;
   }

   public int testId() {
      return this.id;
   }

   public boolean isAir() {
      ++airChecks;
      return this.air;
   }

   public boolean hasBlockEntity() {
      ++blockEntityChecks;
      return this.blockEntity;
   }

   public static void resetAirChecks() {
      airChecks = 0;
   }

   public static int airChecks() {
      return airChecks;
   }

   public static void resetBlockEntityChecks() {
      blockEntityChecks = 0;
   }

   public static int blockEntityChecks() {
      return blockEntityChecks;
   }
}
