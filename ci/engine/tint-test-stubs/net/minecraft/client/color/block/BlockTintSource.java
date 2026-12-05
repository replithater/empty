package net.minecraft.client.color.block;
import net.minecraft.world.level.ColorResolver;
import net.minecraft.world.level.block.state.BlockState;
public final class BlockTintSource {
   private final ColorResolver resolver;
   private final int offset;
   public BlockTintSource(ColorResolver resolver, int offset) {
      this.resolver = resolver;
      this.offset = offset;
   }
   public ColorResolver biomeColorResolver() { return resolver; }
   public int biomeColorYOffset(BlockState state) { return offset + state.yAdjustment(); }
}
