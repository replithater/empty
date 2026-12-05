package net.lax1dude.eaglercraft.v1_8.mesh;

import net.minecraft.world.level.ColorResolver;

/**
 * One-entry identity cache for the resolver-to-tint-row mapping. Worker tint queries
 * commonly repeat the same resolver across adjacent model cells, so repeated calls
 * avoid the four-way identity comparison chain.
 */
final class TintResolverRowCache {
   private ColorResolver lastResolver;
   private int lastRow = -1;

   int lookup(final ColorResolver resolver, final ColorResolver[] resolvers) {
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
      return row;
   }

   void reset() {
      this.lastResolver = null;
      this.lastRow = -1;
   }
}
