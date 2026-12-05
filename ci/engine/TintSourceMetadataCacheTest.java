package net.lax1dude.eaglercraft.v1_8.mesh;

import java.util.ArrayList;
import java.util.List;

import net.minecraft.client.color.block.BlockTintSource;
import net.minecraft.world.level.ColorResolver;
import net.minecraft.world.level.block.state.BlockState;

public final class TintSourceMetadataCacheTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      ColorResolver grass = new ColorResolver() {};
      ColorResolver water = new ColorResolver() {};
      ColorResolver foliage = new ColorResolver() {};
      ColorResolver[] resolvers = {grass, foliage, water};
      TintSourceMetadataCache cache = new TintSourceMetadataCache();

      BlockState stateA = new BlockState(2);
      List<BlockTintSource> small = List.of(
         new BlockTintSource(grass, 0),
         new BlockTintSource(water, 2),
         new BlockTintSource(new ColorResolver() {}, -1)
      );
      cache.update(small, stateA, resolvers);
      check(cache.resolverRow(0) == 0 && cache.yOffset(0) == 2, "grass metadata");
      check(cache.resolverRow(1) == 2 && cache.yOffset(1) == 4, "water metadata");
      check(cache.resolverRow(2) == -1 && cache.yOffset(2) == 1, "unsupported resolver metadata");

      // Force capacity growth and verify every entry is rewritten.
      BlockState stateB = new BlockState(-3);
      List<BlockTintSource> large = new ArrayList<>();
      for (int i = 0; i < 11; ++i) {
         ColorResolver resolver = resolvers[i % resolvers.length];
         large.add(new BlockTintSource(resolver, i - 5));
      }
      cache.update(large, stateB, resolvers);
      for (int i = 0; i < large.size(); ++i) {
         check(cache.resolverRow(i) == i % resolvers.length, "grown resolver row " + i);
         check(cache.yOffset(i) == i - 8, "grown y offset " + i);
      }

      // A smaller subsequent state must overwrite the active prefix and not rely on stale tails.
      List<BlockTintSource> replacement = List.of(new BlockTintSource(foliage, 7));
      cache.update(replacement, stateA, resolvers);
      check(cache.resolverRow(0) == 1 && cache.yOffset(0) == 9,
         "replacement metadata overwrites the active prefix");
      System.out.println("TintSourceMetadataCacheTest PASS metadataEntries=15 capacityGrowth=true");
   }
}
