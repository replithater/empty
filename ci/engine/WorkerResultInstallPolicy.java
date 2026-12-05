package net.minecraft.client.renderer.chunk;

import java.util.ArrayDeque;

/**
 * Selects worker results from separate urgent, normal, and error lanes.
 *
 * <p>Player-priority results retain LIFO insertion order, normal terrain results retain FIFO
 * insertion order, and cheap errors can be drained without consuming the successful-install
 * budget. All queue operations are O(1); callers synchronize on this policy while enqueueing,
 * polling, or clearing it.</p>
 */
public final class WorkerResultInstallPolicy<T extends WorkerResultInstallPolicy.PriorityResult> {
   public interface PriorityResult {
      boolean isPriorityInstall();

      boolean isPriorityResult();

      boolean isErrorResult();
   }

   public static final int DEFAULT_MAX_PRIORITY_BURST = 3;

   private final int maxPriorityBurst;
   private final ArrayDeque<T> errorResults = new ArrayDeque<>();
   private final ArrayDeque<T> priorityResults = new ArrayDeque<>();
   private final ArrayDeque<T> normalResults = new ArrayDeque<>();
   private int consecutivePriorityResults;

   public WorkerResultInstallPolicy(final int maxPriorityBurst) {
      if (maxPriorityBurst < 1) {
         throw new IllegalArgumentException("maxPriorityBurst must be at least one");
      }
      this.maxPriorityBurst = maxPriorityBurst;
   }

   public void enqueue(final T result) {
      if (result == null) {
         throw new IllegalArgumentException("result must not be null");
      }

      if (result.isErrorResult()) {
         if (result.isPriorityResult()) {
            this.errorResults.addFirst(result);
         } else {
            this.errorResults.addLast(result);
         }
      } else if (result.isPriorityInstall()) {
         this.priorityResults.addFirst(result);
      } else {
         this.normalResults.addLast(result);
      }
   }

   /** Poll the next result, servicing one normal result after each bounded urgent burst. */
   public T poll() {
      T selected = this.errorResults.pollFirst();
      if (selected != null) {
         return selected;
      }

      if (this.consecutivePriorityResults >= this.maxPriorityBurst && !this.normalResults.isEmpty()) {
         this.consecutivePriorityResults = 0;
         return this.normalResults.pollFirst();
      }

      selected = this.priorityResults.pollFirst();
      if (selected != null) {
         if (this.consecutivePriorityResults < this.maxPriorityBurst) {
            ++this.consecutivePriorityResults;
         }
         return selected;
      }

      selected = this.normalResults.pollFirst();
      if (selected != null) {
         this.consecutivePriorityResults = 0;
      }
      return selected;
   }

   /** Errors do not install a mesh and may bypass the frame's successful-install cap. */
   public T pollError() {
      return this.errorResults.pollFirst();
   }

   public boolean isEmpty() {
      return this.errorResults.isEmpty() && this.priorityResults.isEmpty() && this.normalResults.isEmpty();
   }

   public int size() {
      return this.errorResults.size() + this.priorityResults.size() + this.normalResults.size();
   }

   public void clear() {
      this.errorResults.clear();
      this.priorityResults.clear();
      this.normalResults.clear();
   }

   public void reset() {
      this.consecutivePriorityResults = 0;
   }

   public int consecutivePriorityResults() {
      return this.consecutivePriorityResults;
   }
}
