package com.mojang.blaze3d.vertex;

/**
 * Bounds per-frame CPU work while retaining rotation of staged GPU uploads.
 * Cancellation has its own bounded maintenance lane so a spent GPU budget
 * never requires a full scan of the ordinary upload queue.
 */
public final class StagedUploadQueueWalkPolicy {
   public static final int MAX_QUEUE_SCAN = 64;
   public static final int MIN_QUEUE_SCAN = 8;
   public static final int MAX_CANCELLATIONS_PER_TURN = 128;

   private StagedUploadQueueWalkPolicy() {
   }

   public static int maxEntriesToVisit(final int queuedEntries, final int maxUploadsThisTurn) {
      if (queuedEntries < 0 || maxUploadsThisTurn < 1) {
         throw new IllegalArgumentException("invalid staged upload queue limits");
      }
      int uploadScaledLimit = maxUploadsThisTurn >= (MAX_QUEUE_SCAN / 4)
         ? MAX_QUEUE_SCAN : maxUploadsThisTurn * 4;
      int boundedLimit = Math.max(MIN_QUEUE_SCAN, Math.min(MAX_QUEUE_SCAN, uploadScaledLimit));
      return Math.min(queuedEntries, boundedLimit);
   }

   public static boolean shouldStopForBudget(final long remainingBytes,
         final int remainingAllocations, final int copyAlignment) {
      if (remainingBytes < 0L || remainingAllocations < 0 || copyAlignment < 1) {
         throw new IllegalArgumentException("invalid remaining GPU upload budget");
      }
      return remainingAllocations == 0 || remainingBytes < copyAlignment;
   }
}
