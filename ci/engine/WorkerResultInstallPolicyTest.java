import net.minecraft.client.renderer.chunk.WorkerResultInstallPolicy;

public final class WorkerResultInstallPolicyTest {
   private static final class Result implements WorkerResultInstallPolicy.PriorityResult {
      final String label;
      final boolean priority;
      final boolean error;

      Result(String label, boolean priority, boolean error) {
         this.label = label;
         this.priority = priority;
         this.error = error;
      }

      @Override
      public boolean isPriorityInstall() {
         return this.priority && !this.error;
      }

      @Override
      public boolean isPriorityResult() {
         return this.priority;
      }

      @Override
      public boolean isErrorResult() {
         return this.error;
      }
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      WorkerResultInstallPolicy<Result> policy = new WorkerResultInstallPolicy<>(3);

      // Normal results are FIFO, urgent results are LIFO, and errors use a dedicated cheap lane.
      policy.enqueue(new Result("normal-oldest", false, false));
      policy.enqueue(new Result("normal-newest", false, false));
      policy.enqueue(new Result("normal-error", false, true));
      policy.enqueue(new Result("priority-3", true, false));
      policy.enqueue(new Result("priority-2", true, false));
      policy.enqueue(new Result("priority-1", true, false));
      policy.enqueue(new Result("priority-error", true, true));

      check(policy.size() == 7, "size tracks all three result lanes");
      check(policy.poll().label.equals("priority-error"), "urgent errors are serviced first");
      check(policy.poll().label.equals("normal-error"), "normal errors are also serviced without consuming install slots");
      check(policy.consecutivePriorityResults() == 0, "error results do not consume the priority burst");
      check(policy.poll().label.equals("priority-1"), "first urgent result remains first");
      check(policy.poll().label.equals("priority-2"), "second urgent result remains ahead");
      check(policy.poll().label.equals("priority-3"), "third urgent result remains ahead");
      check(policy.consecutivePriorityResults() == 3, "priority burst is capped at configured limit");
      check(policy.poll().label.equals("normal-oldest"),
         "oldest normal result gets a turn after three urgent installs");
      check(policy.consecutivePriorityResults() == 0, "normal install resets the urgent streak");
      check(policy.poll().label.equals("normal-newest"), "normal result insertion order is preserved");
      check(policy.isEmpty(), "all three lanes are empty after draining");

      // Urgent work must still drain if no normal result is available.
      policy.enqueue(new Result("urgent-5", true, false));
      policy.enqueue(new Result("urgent-4", true, false));
      policy.enqueue(new Result("urgent-3", true, false));
      policy.enqueue(new Result("urgent-2", true, false));
      policy.enqueue(new Result("urgent-1", true, false));
      for (int i = 1; i <= 5; ++i) {
         check(policy.poll().label.equals("urgent-" + i),
            "priority work does not stall when normal queue is empty");
      }
      check(policy.isEmpty(), "urgent-only queue drains completely");

      // A large priority backlog still gives a late normal result a bounded service slot.
      policy.reset();
      for (int i = 0; i < 50_000; ++i) {
         policy.enqueue(new Result("bulk-" + i, true, false));
      }
      policy.enqueue(new Result("normal-arrived", false, false));
      check(policy.poll().label.equals("bulk-49999"), "large urgent backlog retains LIFO urgent order");
      check(policy.poll().label.equals("bulk-49998"), "second urgent result remains ahead");
      check(policy.poll().label.equals("bulk-49997"), "third urgent result remains ahead");
      check(policy.poll().label.equals("normal-arrived"),
         "late normal result is selected without scanning through urgent backlog");
      check(policy.size() == 49_997, "normal service leaves remaining urgent work queued");

      // Error-only draining bypasses the success cap and does not reset its streak.
      policy.reset();
      for (int i = 0; i < 3; ++i) {
         policy.enqueue(new Result("streak-" + i, true, false));
      }
      for (int i = 0; i < 3; ++i) {
         policy.poll();
      }
      policy.enqueue(new Result("overbudget-error", false, true));
      check(policy.consecutivePriorityResults() == 3, "priority streak is saturated before error drain");
      check(policy.pollError().label.equals("overbudget-error"),
         "over-budget drain can extract a cheap error in O(1)");
      check(policy.consecutivePriorityResults() == 3, "error-only poll does not consume or reset streak");

      policy.clear();
      policy.reset();
      check(policy.isEmpty(), "clear empties all internal result lanes");
      check(policy.consecutivePriorityResults() == 0, "dispose/reset clears scheduler state");
      System.out.println("MeshResultInstallPolicyTest PASS maxPriorityBurst=3 constantTimeLanes=true");
   }
}
