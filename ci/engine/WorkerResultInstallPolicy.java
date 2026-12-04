package net.minecraft.client.renderer.chunk;

import java.util.ArrayDeque;
import java.util.Iterator;

/**
 * Bounds consecutive urgent mesh installs without delaying urgent work when no normal result
 * is waiting. The queue keeps its existing insertion order; this policy only chooses one
 * normal result after a bounded burst of priority results.
 */
public final class WorkerResultInstallPolicy<T extends WorkerResultInstallPolicy.PriorityResult> {
   public interface PriorityResult {
      boolean isPriorityInstall();
   }

   public static final int DEFAULT_MAX_PRIORITY_BURST = 3;

   private final int maxPriorityBurst;
   private int consecutivePriorityResults;

   public WorkerResultInstallPolicy(final int maxPriorityBurst) {
      if (maxPriorityBurst < 1) {
         throw new IllegalArgumentException("maxPriorityBurst must be at least one");
      }
      this.maxPriorityBurst = maxPriorityBurst;
   }

   public T poll(final ArrayDeque<T> queue) {
      if (queue == null) {
         throw new IllegalArgumentException("queue must not be null");
      }
      if (queue.isEmpty()) {
         return null;
      }

      T selected = null;
      if (this.consecutivePriorityResults >= this.maxPriorityBurst) {
         Iterator<T> iterator = queue.iterator();
         while (iterator.hasNext()) {
            T candidate = iterator.next();
            if (!candidate.isPriorityInstall()) {
               iterator.remove();
               selected = candidate;
               break;
            }
         }
      }

      if (selected == null) {
         selected = queue.pollFirst();
      }
      if (selected != null) {
         if (selected.isPriorityInstall()) {
            if (this.consecutivePriorityResults < this.maxPriorityBurst) {
               ++this.consecutivePriorityResults;
            }
         } else {
            this.consecutivePriorityResults = 0;
         }
      }
      return selected;
   }

   public void reset() {
      this.consecutivePriorityResults = 0;
   }

   public int consecutivePriorityResults() {
      return this.consecutivePriorityResults;
   }
}
