package net.lax1dude.eaglercraft.v1_8.mesh;

import net.minecraft.world.level.ColorResolver;

/**
 * One-entry identity cache for the resolver-to-tint-row mapping and its resolved row array.
 * Worker tint queries commonly repeat the same resolver across adjacent model cells, so
 * repeated calls avoid both the resolver scan and the two-dimensional row-array lookup.
 */
final class TintResolverRowCache {
   private ColorResolver lastResolver;
   private int lastRow = -1;
   int[] lastValues;

   int lookup(final ColorResolver resolver, final ColorResolver[] resolvers, final int[][] values) {
      if (resolver == this.lastResolver) {
         return this.lastRow;
      }

      int row = -1;
      for (int i = 0; i < resolvers.length; ++i) {
         if (resolver == resolvers[i]) {
            row = i;
            break;
         }
      }
      this.lastResolver = resolver;
      this.lastRow = row;
      this.lastValues = row < 0 ? null : values[row];
      return row;
   }

   void reset() {
      this.lastResolver = null;
      this.lastRow = -1;
      this.lastValues = null;
   }
}
