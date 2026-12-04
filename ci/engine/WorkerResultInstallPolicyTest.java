import java.util.ArrayDeque;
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
   }

   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   public static void main(String[] args) {
      WorkerResultInstallPolicy<Result> policy = new WorkerResultInstallPolicy<>(3);
      ArrayDeque<Result> queue = new ArrayDeque<>();
      // Normal results arrive FIFO; player-priority results are pushed to the head.
      queue.addLast(new Result("normal-oldest", false, false));
      queue.addLast(new Result("normal-newest", false, false));
      queue.addFirst(new Result("priority-3", true, false));
      queue.addFirst(new Result("priority-2", true, false));
      queue.addFirst(new Result("priority-1", true, false));
      queue.addFirst(new Result("priority-error", true, true));

      check(policy.poll(queue).label.equals("priority-error"),
         "cheap error result is not counted as a successful urgent install");
      check(policy.consecutivePriorityResults() == 0, "error result does not consume priority burst");
      check(policy.poll(queue).label.equals("priority-1"), "first urgent result remains first");
      check(policy.poll(queue).label.equals("priority-2"), "second urgent result remains ahead");
      check(policy.poll(queue).label.equals("priority-3"), "third urgent result remains ahead");
      check(policy.consecutivePriorityResults() == 3, "priority burst is capped at configured limit");
      check(policy.poll(queue).label.equals("normal-oldest"),
         "oldest normal result gets a turn after three urgent installs");
      check(policy.consecutivePriorityResults() == 0, "normal install resets the urgent streak");
      check(policy.poll(queue).label.equals("normal-newest"),
         "normal result insertion order is preserved");

      // Urgent work must still drain if no normal result is available.
      ArrayDeque<Result> urgentOnly = new ArrayDeque<>();
      urgentOnly.addFirst(new Result("urgent-5", true, false));
      urgentOnly.addFirst(new Result("urgent-4", true, false));
      urgentOnly.addFirst(new Result("urgent-3", true, false));
      urgentOnly.addFirst(new Result("urgent-2", true, false));
      urgentOnly.addFirst(new Result("urgent-1", true, false));
      for (int i = 1; i <= 5; ++i) {
         check(policy.poll(urgentOnly).label.equals("urgent-" + i),
            "priority work does not stall when normal queue is empty");
      }
      check(urgentOnly.isEmpty(), "urgent-only queue drains completely");

      // If a normal result appears after a long priority-only interval, it is selected immediately.
      urgentOnly.addFirst(new Result("urgent-latest", true, false));
      urgentOnly.addLast(new Result("normal-arrived", false, false));
      check(policy.poll(urgentOnly).label.equals("normal-arrived"),
         "a queued normal result is serviced immediately after a saturated priority streak");
      check(policy.poll(urgentOnly).label.equals("urgent-latest"),
         "urgent work resumes after the normal fairness slot");
      policy.reset();
      check(policy.consecutivePriorityResults() == 0, "dispose/reset clears scheduler state");
      System.out.println("MeshResultInstallPolicyTest PASS maxPriorityBurst=3 starvationBounded=true");
   }
}
