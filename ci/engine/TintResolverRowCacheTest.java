package net.lax1dude.eaglercraft.v1_8.mesh;

import net.minecraft.world.level.ColorResolver;

public final class TintResolverRowCacheTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      ColorResolver grass = new ColorResolver() {};
      ColorResolver foliage = new ColorResolver() {};
      ColorResolver dryFoliage = new ColorResolver() {};
      ColorResolver water = new ColorResolver() {};
      ColorResolver unknown = new ColorResolver() {};
      ColorResolver[] rows = {grass, foliage, dryFoliage, water};
      TintResolverRowCache cache = new TintResolverRowCache();

      check(cache.lookup(grass, rows) == 0, "grass row");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(grass, rows) == 0, "repeated grass identity");
      }
      check(cache.lookup(foliage, rows) == 1, "foliage row after identity switch");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(foliage, rows) == 1, "repeated foliage identity");
      }
      check(cache.lookup(dryFoliage, rows) == 2, "dry foliage row");
      check(cache.lookup(water, rows) == 3, "water row");
      check(cache.lookup(unknown, rows) == -1, "unknown resolver");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(unknown, rows) == -1, "repeated unknown identity");
      }

      // A transition back to an earlier resolver must replace the previous cache entry.
      check(cache.lookup(grass, rows) == 0, "return to prior resolver identity");
      cache.reset();
      check(cache.lookup(water, rows) == 3, "reset does not change row mapping");
      cache.reset();
      check(cache.lookup(null, rows) == -1, "null remains an unknown resolver after reset");

      System.out.println("TintResolverRowCacheTest PASS knownRows=4 unknownRows=-1 repeatedIdentity=true reset=true");
   }
}
