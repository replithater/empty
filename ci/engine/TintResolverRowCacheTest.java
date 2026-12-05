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
      int[][] values = {
         {11, 12},
         {21, 22},
         {31, 32},
         {41, 42}
      };
      TintResolverRowCache cache = new TintResolverRowCache();

      check(cache.lookup(grass, rows, values) == 0, "grass row");
      check(cache.lastValues == values[0], "grass row array must be cached by identity");
      check(cache.lastValues[1] == 12, "grass row cached values");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(grass, rows, values) == 0, "repeated grass identity");
         check(cache.lastValues == values[0], "repeated grass row array");
      }

      check(cache.lookup(foliage, rows, values) == 1, "foliage row after identity switch");
      check(cache.lastValues == values[1], "foliage row array refresh");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(foliage, rows, values) == 1, "repeated foliage identity");
         check(cache.lastValues == values[1], "repeated foliage row array");
      }

      check(cache.lookup(dryFoliage, rows, values) == 2, "dry foliage row");
      check(cache.lastValues == values[2], "dry foliage row array");
      check(cache.lookup(water, rows, values) == 3, "water row");
      check(cache.lastValues == values[3], "water row array");
      check(cache.lookup(unknown, rows, values) == -1, "unknown resolver");
      check(cache.lastValues == null, "unknown resolver must not retain a tint row");
      for (int i = 0; i < 10_000; ++i) {
         check(cache.lookup(unknown, rows, values) == -1, "repeated unknown identity");
         check(cache.lastValues == null, "unknown row remains null");
      }

      // A transition back to an earlier resolver must replace the previous cache entry.
      check(cache.lookup(grass, rows, values) == 0, "return to prior resolver identity");
      check(cache.lastValues == values[0], "return to prior tint row");
      cache.reset();
      check(cache.lastValues == null, "reset releases cached row array");
      check(cache.lookup(water, rows, values) == 3, "reset does not change row mapping");
      check(cache.lastValues == values[3], "water row is rebound after reset");
      cache.reset();
      check(cache.lookup(null, rows, values) == -1, "null remains an unknown resolver after reset");
      check(cache.lastValues == null, "null resolver does not bind a row array");

      System.out.println("TintResolverRowCacheTest PASS knownRows=4 unknownRows=-1 repeatedIdentity=true rowArrayCached=true reset=true");
   }
}
