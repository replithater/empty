package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.Arrays;
import java.util.List;

import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.ColorResolver;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Reusable per-state tint-source metadata. The snapshot scan calls update only when
 * its current BlockState identity changes, keeping resolver and vertical-offset
 * resolution out of the per-cell tint loop.
 */
final class TintSourceMetadataCache {
   private int[] resolverRows = new int[4];
   private int[] yOffsets = new int[4];

   void update(final List<BlockTintSource> sources, final BlockState state,
         final ColorResolver[] resolvers) {
      int size = sources.size();
      if (size > this.resolverRows.length) {
         int capacity = Math.max(size, this.resolverRows.length << 1);
         this.resolverRows = Arrays.copyOf(this.resolverRows, capacity);
         this.yOffsets = Arrays.copyOf(this.yOffsets, capacity);
      }

      for (int i = 0; i < size; ++i) {
         BlockTintSource source = sources.get(i);
         ColorResolver resolver = source.biomeColorResolver();
         int row = -1;
         for (int r = 0; r < resolvers.length; ++r) {
            if (resolver == resolvers[r]) {
               row = r;
               break;
            }
         }
         this.resolverRows[i] = row;
         this.yOffsets[i] = source.biomeColorYOffset(state);
      }
   }

   int resolverRow(final int sourceIndex) {
      return this.resolverRows[sourceIndex];
   }

   int yOffset(final int sourceIndex) {
      return this.yOffsets[sourceIndex];
   }
}
