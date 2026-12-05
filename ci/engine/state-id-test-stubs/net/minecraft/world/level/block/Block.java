package net.minecraft.world.level.block;

import net.minecraft.world.level.block.state.BlockState;

public final class Block {
   private static int lookupCalls;

   private Block() {
   }

   public static int getId(BlockState state) {
      ++lookupCalls;
      return state.testId();
   }

   public static void resetLookupCalls() {
      lookupCalls = 0;
   }

   public static int lookupCalls() {
      return lookupCalls;
   }
}
