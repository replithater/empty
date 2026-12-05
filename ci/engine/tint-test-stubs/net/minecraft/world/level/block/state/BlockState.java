package net.minecraft.world.level.block.state;
public final class BlockState {
   private final int yAdjustment;
   public BlockState(int yAdjustment) { this.yAdjustment = yAdjustment; }
   public int yAdjustment() { return this.yAdjustment; }
}
