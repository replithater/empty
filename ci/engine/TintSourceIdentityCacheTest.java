public final class TintSourceIdentityCacheTest {
   private static final class Cache {
      private Object lastState;
      private Object lastSources;
      private int lookups;

      Object lookup(Object state) {
         if (state != this.lastState) {
            this.lastState = state;
            this.lastSources = new Object();
            ++this.lookups;
         }
         return this.lastSources;
      }
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      Object grass = new Object();
      Object stone = new Object();
      Cache cache = new Cache();

      Object grassSources = cache.lookup(grass);
      for (int i = 0; i < 1000; ++i) {
         check(cache.lookup(grass) == grassSources,
            "consecutive identical block-state references reuse the same tint-source list");
      }

      Object stoneSources = cache.lookup(stone);
      for (int i = 0; i < 10; ++i) {
         check(cache.lookup(stone) == stoneSources, "second state reuses its contiguous lookup");
      }

      // A one-entry cache must miss after an intervening distinct state.
      check(cache.lookup(grass) != grassSources,
         "returning to an older state after another state performs a fresh lookup");
      check(cache.lookups == 3, "lookup count follows identity runs, not cell count");

      // Equal-looking but distinct state objects must not share tint metadata.
      Object equalLookingState = new Object();
      check(cache.lookup(equalLookingState) != cache.lookup(grass),
         "cache keys use object identity rather than semantic equality");

      System.out.println("TintSourceIdentityCacheTest PASS calls=1015 lookups=5 identityRuns=true");
   }
}
