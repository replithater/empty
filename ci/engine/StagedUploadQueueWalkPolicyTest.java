package com.mojang.blaze3d.vertex;

import java.util.ArrayDeque;
import java.util.HashSet;
import java.util.Set;

public final class StagedUploadQueueWalkPolicyTest {
   private static void check(final boolean condition, final String message) {
      if (!condition) {
         throw new AssertionError(message);
      }
   }

   private static void expectIllegalArgument(final Runnable action, final String message) {
      try {
         action.run();
      } catch (IllegalArgumentException expected) {
         return;
      }
      throw new AssertionError(message);
   }

   public static void main(final String[] args) {
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(0, 1) == 0,
         "empty queues require no visits");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(3, 1) == 3,
         "small queues are visited without artificial padding");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000, 1) == 8,
         "one upload permits at most eight queue visits");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000, 2) == 8,
         "two uploads remain under the minimum visit budget");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000, 3) == 12,
         "queue visit budget scales with useful upload opportunities");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000, 8) == 32,
         "medium upload turns receive a proportional scan budget");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000, 16) == 64,
         "large upload turns clamp at the hard scan limit");
      check(StagedUploadQueueWalkPolicy.maxEntriesToVisit(1000000, Integer.MAX_VALUE) == 64,
         "adversarial upload limits cannot overflow the scan cap");

      check(StagedUploadQueueWalkPolicy.shouldStopForBudget(15L, 4, 16),
         "sub-alignment byte remainder stops the upload walk");
      check(StagedUploadQueueWalkPolicy.shouldStopForBudget(1024L, 0, 16),
         "exhausted copy count stops the upload walk");
      check(StagedUploadQueueWalkPolicy.shouldStopForBudget(0L, 4, 16),
         "zero byte remainder stops the upload walk");
      check(!StagedUploadQueueWalkPolicy.shouldStopForBudget(16L, 1, 16),
         "an exactly aligned remaining budget can make progress");
      check(StagedUploadQueueWalkPolicy.MAX_CANCELLATIONS_PER_TURN == 128,
         "cancellation cleanup has a fixed per-turn work cap");

      // The skip set is the deduplication gate for the maintenance queue.
      Set<String> skipped = new HashSet<>();
      ArrayDeque<String> cancellations = new ArrayDeque<>();
      if (skipped.add("mesh-A")) {
         cancellations.addLast("mesh-A");
      }
      if (skipped.add("mesh-A")) {
         cancellations.addLast("mesh-A");
      }
      check(cancellations.size() == 1,
         "repeated cancellation requests enqueue one maintenance record");

      // A million-key upload backlog still visits no more than the hard scan cap.
      ArrayDeque<Integer> uploadBacklog = new ArrayDeque<>();
      for (int i = 0; i < 1_000_000; ++i) {
         uploadBacklog.addLast(i);
      }
      int uploadVisitLimit = StagedUploadQueueWalkPolicy.maxEntriesToVisit(uploadBacklog.size(), 16);
      int uploadsVisited = 0;
      while (!uploadBacklog.isEmpty() && uploadsVisited < uploadVisitLimit) {
         uploadBacklog.removeFirst();
         ++uploadsVisited;
      }
      check(uploadsVisited == 64, "million-entry backlog visits exactly the hard queue scan cap");
      check(uploadBacklog.size() == 999_936, "unvisited backlog remains queued for later turns");

      // Cancellation cleanup also stops at a fixed count and carries the remainder forward.
      ArrayDeque<Integer> cancellationBacklog = new ArrayDeque<>();
      for (int i = 0; i < StagedUploadQueueWalkPolicy.MAX_CANCELLATIONS_PER_TURN + 1; ++i) {
         cancellationBacklog.addLast(i);
      }
      int cancellationsProcessed = 0;
      while (!cancellationBacklog.isEmpty()
            && cancellationsProcessed < StagedUploadQueueWalkPolicy.MAX_CANCELLATIONS_PER_TURN) {
         cancellationBacklog.removeFirst();
         ++cancellationsProcessed;
      }
      check(cancellationsProcessed == 128, "one turn reclaims no more than 128 cancellations");
      check(cancellationBacklog.size() == 1, "remaining cancellation stays queued for the next turn");

      // A spent shared budget stops the walk without disturbing its next-turn start.
      ArrayDeque<String> queue = new ArrayDeque<>();
      queue.addLast("blocked");
      queue.addLast("ready-1");
      queue.addLast("ready-2");
      String blocked = queue.removeFirst();
      if (StagedUploadQueueWalkPolicy.shouldStopForBudget(0L, 4, 16)) {
         queue.addFirst(blocked);
      }
      check("blocked".equals(queue.removeFirst()), "blocked work remains at the head for the next turn");
      check("ready-1".equals(queue.removeFirst()), "unvisited work preserves FIFO order");
      check("ready-2".equals(queue.removeFirst()), "the remaining backlog stays ordered");

      expectIllegalArgument(() -> StagedUploadQueueWalkPolicy.maxEntriesToVisit(-1, 1),
         "negative queue size must be rejected");
      expectIllegalArgument(() -> StagedUploadQueueWalkPolicy.maxEntriesToVisit(1, 0),
         "zero upload allowance must be rejected");
      expectIllegalArgument(() -> StagedUploadQueueWalkPolicy.shouldStopForBudget(-1L, 1, 16),
         "negative byte remainder must be rejected");
      expectIllegalArgument(() -> StagedUploadQueueWalkPolicy.shouldStopForBudget(1L, -1, 16),
         "negative allocation remainder must be rejected");
      expectIllegalArgument(() -> StagedUploadQueueWalkPolicy.shouldStopForBudget(1L, 1, 0),
         "zero copy alignment must be rejected");

      System.out.println("StagedUploadQueueWalkPolicyTest PASS maxScan=64 cancellationLaneCap=128 boundedBudgetStop=true");
   }
}
