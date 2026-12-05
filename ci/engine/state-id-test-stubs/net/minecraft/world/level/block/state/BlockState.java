package net.minecraft.world.level.block.state;

public final class BlockState {
   private final int id;
   public BlockState(int id) {
      this.id = id;
   }
   public int testId() {
      return this.id;
   }
}
