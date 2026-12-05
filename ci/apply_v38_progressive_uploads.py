#!/usr/bin/env python3
"""Apply the V38 progressive chunk-upload source and regression-test overlay."""

from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent / "handoff" / "V37-26.2-Handoff-20261202" / "SOURCE" / "project"


def read(rel: str) -> str:
    p = ROOT / rel
    if not p.is_file():
        raise SystemExit(f"required source file missing: {rel}")
    return p.read_text()


def write(rel: str, value: str) -> None:
    (ROOT / rel).write_text(value)


def replace_once(src: str, old: str, new: str, label: str) -> str:
    count = src.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected exactly one anchor, found {count}")
    return src.replace(old, new, 1)


# 1. Make upload budgets strict and expose the remaining per-frame allowance.
budget = r'''package com.mojang.blaze3d.vertex;

/**
 * Per-frame allowance shared by all chunk vertex/index arenas during one GPU upload pass.
 * Each record is one GPU copy operation; oversized meshes must be sliced by the caller.
 */
public final class GpuUploadBudget {
   private final long maxBytes;
   private final int maxAllocations;
   private long uploadedBytes;
   private int uploadedAllocations;

   public GpuUploadBudget(final long maxBytes, final int maxAllocations) {
      if (maxBytes < 0L) {
         throw new IllegalArgumentException("maxBytes must be non-negative");
      }
      if (maxAllocations < 1) {
         throw new IllegalArgumentException("maxAllocations must be at least one");
      }
      this.maxBytes = maxBytes;
      this.maxAllocations = maxAllocations;
   }

   public static GpuUploadBudget unbounded() {
      return new GpuUploadBudget(Long.MAX_VALUE, Integer.MAX_VALUE);
   }

   public boolean canUpload(final long bytes) {
      if (bytes < 0L) {
         throw new IllegalArgumentException("bytes must be non-negative");
      }
      return this.uploadedAllocations < this.maxAllocations
         && bytes <= this.remainingBytes();
   }

   public void recordUpload(final long bytes) {
      if (!this.canUpload(bytes)) {
         throw new IllegalStateException("GPU upload budget exceeded");
      }
      this.uploadedBytes += bytes;
      this.uploadedAllocations++;
   }

   public boolean isExhausted() {
      return this.uploadedAllocations >= this.maxAllocations
         || this.uploadedBytes >= this.maxBytes;
   }

   public long remainingBytes() {
      return Math.max(0L, this.maxBytes - this.uploadedBytes);
   }

   public int remainingAllocations() {
      return Math.max(0, this.maxAllocations - this.uploadedAllocations);
   }

   public long uploadedBytes() {
      return this.uploadedBytes;
   }

   public int uploadedAllocations() {
      return this.uploadedAllocations;
   }
}
'''
write("game/src/main/java/com/mojang/blaze3d/vertex/GpuUploadBudget.java", budget)


# 2. Give staging backends explicit copy alignment, bounded CPU overflow, and subrange copies.
staging_rel = "game/src/main/java/com/mojang/blaze3d/vertex/StagingBuffer.java"
staging = read(staging_rel)

old_try_append = '''   public StagingBuffer.@Nullable BufferHandle tryAppend(final ByteBuffer buffer) {
      int writeOffset = this.nextWriteOffset;
      int bufferSize = buffer.remaining();
      ByteBuffer writeBuffer = this.getWriteBuffer();
      if (bufferSize > writeBuffer.capacity()) {
         throw new IllegalArgumentException("Cannot fit allocation of size " + bufferSize + " into staging buffer of size " + writeBuffer.capacity());
      }

      if (bufferSize > writeBuffer.capacity() - writeOffset) {
         return null;
      }

      MemoryUtil.memCopy(buffer, writeBuffer.position(writeOffset));
      this.nextWriteOffset += bufferSize;
      this.usedBufferCount++;
      return new StagingBuffer.BufferHandle(writeOffset, bufferSize);
   }'''
new_try_append = '''   public StagingBuffer.@Nullable BufferHandle tryAppend(final ByteBuffer buffer) {
      int bufferSize = buffer.remaining();
      int alignment = this.copyAlignment();
      if (alignment < 1 || (alignment & (alignment - 1)) != 0) {
         throw new IllegalStateException("Staging copy alignment must be a positive power of two");
      }

      long alignedOffsetLong = ((long)this.nextWriteOffset + alignment - 1L) & ~(alignment - 1L);
      long alignedSizeLong = ((long)bufferSize + alignment - 1L) & ~(alignment - 1L);
      if (alignedSizeLong > Integer.MAX_VALUE) {
         throw new IllegalArgumentException("Staging allocation is too large: " + alignedSizeLong);
      }
      ByteBuffer writeBuffer = this.getWriteBuffer();
      if (alignedSizeLong > writeBuffer.capacity()) {
         StagingBuffer.BufferHandle overflow = this.tryAppendOverflow(buffer, (int)alignedSizeLong);
         if (overflow != null) {
            return overflow;
         }
         throw new IllegalArgumentException("Cannot fit aligned allocation of size " + alignedSizeLong
            + " into staging buffer or bounded overflow storage");
      }
      if (alignedOffsetLong + alignedSizeLong > writeBuffer.capacity()) {
         StagingBuffer.BufferHandle overflow = this.tryAppendOverflow(buffer, (int)alignedSizeLong);
         if (overflow != null) {
            return overflow;
         }
         return null;
      }

      int writeOffset = (int)alignedOffsetLong;
      int storedSize = (int)alignedSizeLong;
      MemoryUtil.memCopy(buffer, writeBuffer.position(writeOffset));
      for (int i = bufferSize; i < storedSize; ++i) {
         writeBuffer.put(writeOffset + i, (byte)0);
      }

      this.nextWriteOffset = writeOffset + storedSize;
      this.usedBufferCount++;
      return new StagingBuffer.BufferHandle(writeOffset, storedSize);
   }'''
staging = replace_once(staging, old_try_append, new_try_append, "StagingBuffer.tryAppend")

staging = replace_once(
    staging,
    "   protected abstract ByteBuffer getWriteBuffer();",
    "   protected abstract ByteBuffer getWriteBuffer();\n\n   /** Alignment required by this backend's GPU copy operation. */\n   protected abstract int copyAlignment();",
    "StagingBuffer.copyAlignment declaration",
)

staging = replace_once(
    staging,
    "   protected abstract int copyAlignment();",
    '''   protected abstract int copyAlignment();

   /** Optional bounded overflow arena for CPU-write staging backends. */
   protected BufferHandle tryAppendOverflow(final ByteBuffer buffer, final int storedSize) { return null; }

   protected void copyOverflowTo(final CommandEncoder encoder, final GpuBuffer dstBuffer, final long dstOffset,
         final ByteBuffer overflowBuffer, final long sourceOffset, final long copySize) {
      throw new UnsupportedOperationException("This staging backend does not support overflow storage");
   }

   protected void releaseOverflowHandle() { }''',
    "StagingBuffer overflow hooks",
)

staging = replace_once(
    staging,
    '''   public class BufferHandle implements AutoCloseable {
      private final int offset;
      private final int size;
      private boolean closed;

      public BufferHandle(final int offset, final int size) {
         this.offset = offset;
         this.size = size;
      }

      private void checkValidFor(final StagingBuffer stagingBuffer) {
         if (this.closed) {
            throw new IllegalStateException("Buffer has already been closed");
         }

         if (stagingBuffer != StagingBuffer.this) {
            throw new IllegalArgumentException("Buffer is not valid for " + stagingBuffer);
         }
      }

      public long size() {
         return this.size;
      }

      @Override
      public void close() {
         if (!this.closed) {
            this.closed = true;
            StagingBuffer.this.usedBufferCount--;
         }
      }
   }''',
    '''   public class BufferHandle implements AutoCloseable {
      private final int offset;
      private final int size;
      private final @Nullable ByteBuffer overflowBuffer;
      private boolean closed;

      public BufferHandle(final int offset, final int size) {
         this(offset, size, null);
      }

      private BufferHandle(final int offset, final int size, final @Nullable ByteBuffer overflowBuffer) {
         this.offset = offset;
         this.size = size;
         this.overflowBuffer = overflowBuffer;
      }

      private void checkValidFor(final StagingBuffer stagingBuffer) {
         if (this.closed) {
            throw new IllegalStateException("Buffer has already been closed");
         }

         if (stagingBuffer != StagingBuffer.this) {
            throw new IllegalArgumentException("Buffer is not valid for " + stagingBuffer);
         }
      }

      public long size() {
         return this.size;
      }

      @Override
      public void close() {
         if (!this.closed) {
            this.closed = true;
            if (this.overflowBuffer == null) {
               StagingBuffer.this.usedBufferCount--;
            } else {
               StagingBuffer.this.releaseOverflowHandle();
            }
         }
      }
   }''',
    "StagingBuffer overflow handle storage",
)

staging = replace_once(
    staging,
    '''   private static class Cpu extends StagingBuffer {
      private final ByteBuffer stagingBuffer;

      private Cpu(final int bufferSize) {
         this.stagingBuffer = MemoryUtil.memAlloc(bufferSize);
      }''',
    '''   private static class Cpu extends StagingBuffer {
      private final ByteBuffer stagingBuffer;
      private final int maxOverflowBytes;
      private @Nullable ByteBuffer overflowBuffer;
      private int overflowWriteOffset;
      private int overflowHandleCount;

      private Cpu(final int bufferSize) {
         this.stagingBuffer = MemoryUtil.memAlloc(bufferSize);
         this.maxOverflowBytes = Math.min(8 * 1024 * 1024, Math.max(1024 * 1024, bufferSize / 2));
      }''',
    "CPU overflow arena fields",
)

staging = replace_once(
    staging,
    '''      protected ByteBuffer getWriteBuffer() {
         return this.stagingBuffer;
      }''',
    '''      protected ByteBuffer getWriteBuffer() {
         return this.stagingBuffer;
      }

      @Override
      protected int copyAlignment() {
         return 1;
      }

      @Override
      protected StagingBuffer.BufferHandle tryAppendOverflow(final ByteBuffer buffer, final int storedSize) {
         // Fixed-capacity secondary arena absorbs short chunk-install bursts without an
         // unbounded memory expansion or an unbudgeted full-ring GPU drain.
         if (storedSize > this.maxOverflowBytes) {
            return null;
         }
         if (this.overflowBuffer == null) {
            this.overflowBuffer = MemoryUtil.memAlloc(this.maxOverflowBytes);
         }
         if (this.overflowWriteOffset + storedSize > this.overflowBuffer.capacity()) {
            if (this.overflowHandleCount != 0) {
               return null;
            }
            this.overflowWriteOffset = 0;
         }
         if (this.overflowWriteOffset + storedSize > this.overflowBuffer.capacity()) {
            return null;
         }

         int writeOffset = this.overflowWriteOffset;
         int sourceSize = buffer.remaining();
         MemoryUtil.memCopy(buffer, this.overflowBuffer.position(writeOffset));
         for (int i = sourceSize; i < storedSize; ++i) {
            this.overflowBuffer.put(writeOffset + i, (byte)0);
         }
         this.overflowWriteOffset = writeOffset + storedSize;
         this.overflowHandleCount++;
         return new BufferHandle(writeOffset, storedSize, this.overflowBuffer);
      }

      @Override
      protected void copyOverflowTo(final CommandEncoder encoder, final GpuBuffer dstBuffer,
            final long dstOffset, final ByteBuffer overflowBuffer, final long sourceOffset, final long copySize) {
         encoder.writeToBuffer(dstBuffer.slice(dstOffset, copySize),
            overflowBuffer.slice((int)sourceOffset, (int)copySize));
      }

      @Override
      protected void releaseOverflowHandle() {
         if (this.overflowHandleCount <= 0) {
            throw new IllegalStateException("CPU staging overflow handle underflow");
         }
         if (--this.overflowHandleCount == 0) {
            this.overflowWriteOffset = 0;
         }
      }''',
    "CPU overflow implementation",
)

staging = replace_once(
    staging,
    '''      protected ByteBuffer getWriteBuffer() {
         return this.currentBuffer;
      }''',
    '''      protected ByteBuffer getWriteBuffer() {
         return this.currentBuffer;
      }

      @Override
      protected int copyAlignment() {
         // Vulkan vkCmdCopyBuffer requires source offset, destination offset and size
         // to be multiples of four bytes. WebGPU's mapped-buffer path uses the same safe unit.
         return 4;
      }''',
    "persistently mapped staging alignment",
)

staging = replace_once(
    staging,
    '''      public void copyTo(final StagingBuffer.BufferHandle srcBuffer, final GpuBuffer dstBuffer, final long dstOffset) {
         srcBuffer.checkValidFor(StagingBuffer.this);
         StagingBuffer.this.copyTo(this.encoder, dstBuffer, dstOffset, srcBuffer.offset, srcBuffer.size);
      }''',
    '''      public void copyTo(final StagingBuffer.BufferHandle srcBuffer, final GpuBuffer dstBuffer, final long dstOffset) {
         this.copyTo(srcBuffer, dstBuffer, dstOffset, 0L, srcBuffer.size);
      }

      /** Copy a bounded subrange while retaining the original staging handle across frames. */
      public void copyTo(final StagingBuffer.BufferHandle srcBuffer, final GpuBuffer dstBuffer,
            final long dstOffset, final long sourceOffset, final long copySize) {
         srcBuffer.checkValidFor(StagingBuffer.this);
         if (sourceOffset < 0L || copySize < 0L || sourceOffset > srcBuffer.size
               || copySize > srcBuffer.size - sourceOffset) {
            throw new IllegalArgumentException("Staging copy range is outside its source handle");
         }
         int alignment = StagingBuffer.this.copyAlignment();
         long absoluteSourceOffset = (long)srcBuffer.offset + sourceOffset;
         if (absoluteSourceOffset % alignment != 0L || dstOffset % alignment != 0L
               || copySize % alignment != 0L) {
            throw new IllegalArgumentException("Staging copy range violates backend alignment of " + alignment);
         }
         if (srcBuffer.overflowBuffer != null) {
            StagingBuffer.this.copyOverflowTo(this.encoder, dstBuffer, dstOffset,
               srcBuffer.overflowBuffer, absoluteSourceOffset, copySize);
         } else {
            StagingBuffer.this.copyTo(this.encoder, dstBuffer, dstOffset, absoluteSourceOffset, copySize);
         }
      }''',
    "StagingBuffer.Uploader.copyTo overload",
)

staging = replace_once(
    staging,
    '''      @Override
      public void close() {
         MemoryUtil.memFree(this.stagingBuffer);
      }''',
    '''      @Override
      public void close() {
         if (this.overflowBuffer != null) {
            MemoryUtil.memFree(this.overflowBuffer);
            this.overflowBuffer = null;
            this.overflowWriteOffset = 0;
         }
         MemoryUtil.memFree(this.stagingBuffer);
      }''',
    "release CPU overflow arena native memory",
)

write(staging_rel, staging)


# 3. Replace whole-allocation uploads with persistent, budgeted upload cursors.
uber_rel = "game/src/main/java/com/mojang/blaze3d/vertex/UberGpuBuffer.java"
uber = read(uber_rel)

# Maintain a per-arena round-robin cursor independent of hash-map iteration order.
staged_map_fields = list(re.finditer(
    r"(?m)^[ \t]*private final [^\n]*stagedAllocations[^\n]*;$", uber
))
if len(staged_map_fields) != 1:
    raise SystemExit(f"expected one stagedAllocations field, found {len(staged_map_fields)}")
staged_fields_end = staged_map_fields[0].end()
uber = uber[:staged_fields_end] + """
   private final java.util.ArrayDeque<T> stagedAllocationOrder = new java.util.ArrayDeque<>();
   private final java.util.HashSet<T> stagedAllocationOrderSet = new java.util.HashSet<>();
   private final java.util.ArrayDeque<T> stagedAllocationDeferredOrder = new java.util.ArrayDeque<>();""" + uber[staged_fields_end:]

old_add = '''   public <U extends T> boolean addAllocation(final U allocationKey, final UberGpuBuffer.UploadCallback<U> callback, final ByteBuffer buffer) {
      StagingBuffer.BufferHandle handle = this.stagingBuffer.tryAppend(buffer);
      if (handle == null) {
         return false;
      }

      UberGpuBuffer.StagedAllocationEntry<U> entry = new UberGpuBuffer.StagedAllocationEntry<>(handle, callback);
      UberGpuBuffer.StagedAllocationEntry<? extends T> oldEntry = (UberGpuBuffer.StagedAllocationEntry<? extends T>)this.stagedAllocations
         .put(allocationKey, entry);
      if (oldEntry != null) {
         oldEntry.close();
      }

      return true;
   }'''
new_add = '''   public <U extends T> boolean addAllocation(final U allocationKey, final UberGpuBuffer.UploadCallback<U> callback, final ByteBuffer buffer) {
      StagingBuffer.BufferHandle handle = this.stagingBuffer.tryAppend(buffer);
      if (handle == null) {
         return false;
      }

      UberGpuBuffer.StagedAllocationEntry<U> entry = new UberGpuBuffer.StagedAllocationEntry<>(handle, callback);
      UberGpuBuffer.StagedAllocationEntry<? extends T> oldEntry =
         (UberGpuBuffer.StagedAllocationEntry<? extends T>)this.stagedAllocations.put(allocationKey, entry);
      this.skippedStagedAllocations.remove(allocationKey);
      this.enqueueStagedAllocation(allocationKey);
      if (oldEntry != null) {
         this.releasePendingAllocation(oldEntry);
         oldEntry.close();
      }

      return true;
   }'''
uber = replace_once(uber, old_add, new_add, "UberGpuBuffer.addAllocation")

method_start_token = '''   public boolean uploadStagedAllocations(final GpuDevice gpuDevice, final StagingBuffer.Uploader uploader,
         final GpuUploadBudget budget, final int maxUploadsThisTurn) {'''
method_start = uber.find(method_start_token)
if method_start < 0:
    raise SystemExit("UberGpuBuffer upload method start not found")
method_end = uber.find("\n   /** True when this arena has staged data waiting for the next GPU upload pass. */", method_start)
if method_end < 0:
    raise SystemExit("UberGpuBuffer upload method end marker not found")

progressive_method = '''   public boolean uploadStagedAllocations(final GpuDevice gpuDevice, final StagingBuffer.Uploader uploader,
         final GpuUploadBudget budget, final int maxUploadsThisTurn) {
      if (maxUploadsThisTurn < 1) {
         throw new IllegalArgumentException("maxUploadsThisTurn must be at least one");
      }
      uploader.checkValidFor(this.stagingBuffer);
      boolean newHeapCreatedOrDestroyed = false;
      int uploadsThisTurn = 0;
      int copyAlignment = this.stagingBuffer.copyAlignment();

      try (Zone var22 = Profiler.get().zone("uploadStagedAllocations")) {
         int entriesVisitedThisTurn = 0;
         int maxEntriesToVisitThisTurn = this.stagedAllocationOrder.size();

         try {
            while (!this.stagedAllocationOrder.isEmpty()
                  && entriesVisitedThisTurn < maxEntriesToVisitThisTurn
                  && uploadsThisTurn < maxUploadsThisTurn) {
            T key = this.stagedAllocationOrder.removeFirst();
            this.stagedAllocationOrderSet.remove(key);
            ++entriesVisitedThisTurn;
            UberGpuBuffer.StagedAllocationEntry<? extends T> staged = this.stagedAllocations.get(key);
            if (staged == null) {
               continue;
            }
            try {
            boolean skipped = this.skippedStagedAllocations.contains(key);
            long allocationSize = staged.buffer.size();

            // Cancellation drains staging ownership without spending the frame's GPU-copy budget.
            if (skipped) {
               this.stagedAllocations.remove(key);
               this.skippedStagedAllocations.remove(key);
               this.releasePendingAllocation(staged);
               staged.close();
               continue;
            }

            // Empty meshes still complete their replacement without issuing an invalid zero-byte copy.
            if (allocationSize == 0L) {
               this.stagedAllocations.remove(key);
               this.freeAllocation(key);
               try {
                  runCallbackUnchecked(key, staged);
               } finally {
                  staged.close();
               }
               continue;
            }

            // Keep scanning for cancellation and empty meshes after the GPU budget is spent.
            // Defer ordinary uploads in reusable scratch storage, then restore their order at
            // the front so keys already served this turn remain rotated behind them.
            if (budget.remainingBytes() < copyAlignment || budget.remainingAllocations() <= 0) {
               staged.deferredFrames++;
               this.stagedAllocationDeferredOrder.addLast(key);
               continue;
            }

            long remainingBytes = allocationSize - staged.uploadedBytes;
            long copyBytes = Math.min(remainingBytes, budget.remainingBytes());
            if (copyBytes < remainingBytes) {
               copyBytes -= copyBytes % copyAlignment;
            }
            if (copyBytes <= 0L || !budget.canUpload(copyBytes)) {
               staged.deferredFrames++;
               this.enqueueStagedAllocation(key);
               continue;
            }

            // Allocate the replacement separately. The old live mesh remains in allocationMap
            // until its final replacement slice has been queued.
            if (staged.pendingAllocation == null) {
               TlsfAllocator.Allocation allocation = null;
               for (Pair<TlsfAllocator, UberGpuBuffer.UberGpuBufferHeap> node : this.nodes) {
                  allocation = node.getFirst().allocate(allocationSize, this.alignSize);
                  if (allocation != null) {
                     break;
                  }
               }

               if (allocation == null) {
                  if (allocationSize > this.heapSize) {
                     throw new IllegalStateException("Staged mesh of " + allocationSize
                        + " bytes exceeds uber-buffer heap size " + this.heapSize);
                  }
                  try (Zone var25 = Profiler.get().zone("createNewHeap")) {
                     String heapName = String.format(Locale.ROOT, "%s %d", this.name, this.nodes.size());
                     UberGpuBuffer.UberGpuBufferHeap newHeap =
                        new UberGpuBuffer.UberGpuBufferHeap(this.heapSize, gpuDevice, this.bufferUsage, heapName);
                     TlsfAllocator newTlsfAllocator = new TlsfAllocator(newHeap);
                     this.nodes.add(new Pair<>(newTlsfAllocator, newHeap));
                     allocation = newTlsfAllocator.allocate(allocationSize, this.alignSize);
                     newHeapCreatedOrDestroyed = true;
                  }
               }
               if (allocation == null) {
                  staged.deferredFrames++;
                  this.enqueueStagedAllocation(key);
                  continue;
               }
               staged.pendingAllocation = allocation;
            }

            TlsfAllocator.Allocation pending = staged.pendingAllocation;
            TlsfAllocator.Heap allocationHeap = pending.getHeap();
            GpuBuffer destination = ((UberGpuBuffer.UberGpuBufferHeap)allocationHeap).gpuBuffer;
            long destinationOffset = pending.getOffsetFromHeap() + staged.uploadedBytes;
            uploader.copyTo(staged.buffer, destination, destinationOffset, staged.uploadedBytes, copyBytes);
            staged.uploadedBytes += copyBytes;
            budget.recordUpload(copyBytes);
            uploadsThisTurn++;

            if (staged.uploadedBytes == allocationSize) {
               this.stagedAllocations.remove(key);
               staged.pendingAllocation = null;
               this.freeAllocation(key);
               this.allocationMap.put(key, pending);
               this.allocatedBytes += pending.getSize();
               try {
                  runCallbackUnchecked(key, staged);
               } finally {
                  staged.close();
               }
            } else {
               staged.deferredFrames++;
               this.enqueueStagedAllocation(key);
            }
            } catch (RuntimeException | Error failure) {
               // Device/encoder failures must not orphan a still-live staged result.
               if (this.stagedAllocations.containsKey(key)) {
                  this.enqueueStagedAllocation(key);
               }
               throw failure;
            }
            }
         } finally {
            // Restore deferred keys in reverse-pop/front-add order to preserve their original FIFO order.
            while (!this.stagedAllocationDeferredOrder.isEmpty()) {
               T deferredKey = this.stagedAllocationDeferredOrder.removeLast();
               if (this.stagedAllocations.containsKey(deferredKey)
                     && this.stagedAllocationOrderSet.add(deferredKey)) {
                  this.stagedAllocationOrder.addFirst(deferredKey);
               }
            }
         }
      }

      // Do not release completely-free heaps while staged replacements remain deferred.
      if (this.stagedAllocations.isEmpty()) {
         this.skippedStagedAllocations.clear();
         this.stagedAllocationOrder.clear();
         this.stagedAllocationOrderSet.clear();
         this.stagedAllocationDeferredOrder.clear();
         return this.releaseCompletelyFreeHeaps() || newHeapCreatedOrDestroyed;
      }
      return newHeapCreatedOrDestroyed;
   }
'''
uber = uber[:method_start] + progressive_method + uber[method_end:]

# Add the pending-allocation release helper beside the existing allocation lookup API.
lookup_anchor = '''   public TlsfAllocator.@Nullable Allocation getAllocation(final T allocationKey) {'''
release_helper = '''   private void enqueueStagedAllocation(final T key) {
      if (this.stagedAllocationOrderSet.add(key)) {
         this.stagedAllocationOrder.addLast(key);
      }
   }

   private void releasePendingAllocation(final UberGpuBuffer.StagedAllocationEntry<?> staged) {
      TlsfAllocator.Allocation allocation = staged.pendingAllocation;
      if (allocation == null) {
         return;
      }
      for (Pair<TlsfAllocator, UberGpuBuffer.UberGpuBufferHeap> node : this.nodes) {
         if (node.getSecond() == allocation.getHeap()) {
            node.getFirst().free(allocation);
            break;
         }
      }
      staged.pendingAllocation = null;
   }

'''
uber = replace_once(uber, lookup_anchor, release_helper + lookup_anchor, "pending allocation release helper")

# Track remaining bytes and partial-upload queue age through the existing debug surface.
old_staged_bytes = '''   public long eaglerStagedBytes() {
      long bytes = 0L;
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> entry : this.stagedAllocations.values()) {
         bytes += entry.buffer.size();
      }
      return bytes;
   }'''
new_staged_bytes = '''   public long eaglerStagedBytes() {
      long bytes = 0L;
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> entry : this.stagedAllocations.values()) {
         bytes += entry.buffer.size() - entry.uploadedBytes;
      }
      return bytes;
   }

   @VisibleForDebug
   public int eaglerPartialUploadCount() {
      int count = 0;
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> entry : this.stagedAllocations.values()) {
         if (entry.uploadedBytes > 0L) {
            ++count;
         }
      }
      return count;
   }

   @VisibleForDebug
   public long eaglerOldestPendingUploadAgeFrames() {
      long oldest = 0L;
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> entry : this.stagedAllocations.values()) {
         oldest = Math.max(oldest, entry.deferredFrames);
      }
      return oldest;
   }

   @VisibleForDebug
   public long eaglerOldestPendingUploadBytes() {
      long oldestBytes = 0L;
      long oldestAge = -1L;
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> entry : this.stagedAllocations.values()) {
         if (entry.deferredFrames > oldestAge) {
            oldestAge = entry.deferredFrames;
            oldestBytes = entry.buffer.size() - entry.uploadedBytes;
         }
      }
      return oldestBytes;
   }'''
uber = replace_once(uber, old_staged_bytes, new_staged_bytes, "remaining staged bytes and partial telemetry")

old_close = '''   @Override
   public void close() {
      this.stagedAllocations.values().forEach(UberGpuBuffer.StagedAllocationEntry::close);
      this.stagedAllocations.clear();
      this.skippedStagedAllocations.clear();
      this.allocationMap.clear();
      this.allocatedBytes = 0L;

      for (Pair<TlsfAllocator, UberGpuBuffer.UberGpuBufferHeap> node : this.nodes) {
         ((UberGpuBuffer.UberGpuBufferHeap)node.getSecond()).gpuBuffer.close();
      }

      this.nodes.clear();
   }'''
new_close = '''   @Override
   public void close() {
      for (UberGpuBuffer.StagedAllocationEntry<? extends T> staged : this.stagedAllocations.values()) {
         this.releasePendingAllocation(staged);
         staged.close();
      }
      this.stagedAllocations.clear();
      this.skippedStagedAllocations.clear();
      this.stagedAllocationOrder.clear();
      this.stagedAllocationOrderSet.clear();
      this.stagedAllocationDeferredOrder.clear();
      this.allocationMap.clear();
      this.allocatedBytes = 0L;

      for (Pair<TlsfAllocator, UberGpuBuffer.UberGpuBufferHeap> node : this.nodes) {
         ((UberGpuBuffer.UberGpuBufferHeap)node.getSecond()).gpuBuffer.close();
      }

      this.nodes.clear();
   }'''
uber = replace_once(uber, old_close, new_close, "UberGpuBuffer.close")
old_record = '''   private record StagedAllocationEntry<T>(StagingBuffer.BufferHandle buffer, UberGpuBuffer.@Nullable UploadCallback<T> callback) implements AutoCloseable {
      @Override
      public void close() {
         this.buffer.close();
      }
   }'''
new_record = '''   private static final class StagedAllocationEntry<T> implements AutoCloseable {
      final StagingBuffer.BufferHandle buffer;
      final UberGpuBuffer.@Nullable UploadCallback<T> callback;
      long uploadedBytes;
      long deferredFrames;
      TlsfAllocator.@Nullable Allocation pendingAllocation;

      StagedAllocationEntry(final StagingBuffer.BufferHandle buffer,
            final UberGpuBuffer.@Nullable UploadCallback<T> callback) {
         this.buffer = buffer;
         this.callback = callback;
      }

      @Override
      public void close() {
         this.buffer.close();
      }
   }'''
uber = replace_once(uber, old_record, new_record, "mutable progressive upload record")
write(uber_rel, uber)

# Bound each render-layer lane's turn so a solid-layer backlog cannot monopolize
# the shared per-frame copy allowance before cutout/translucent lanes are visited.
dispatcher_rel = "game/src/main/java/net/minecraft/client/renderer/chunk/SectionRenderDispatcher.java"
dispatcher = read(dispatcher_rel)
dispatcher, fair_turn_changes = re.subn(
    r"(GPU_UPLOADS_PER_ARENA_TURN\s*=\s*)\d+",
    r"\g<1>2",
    dispatcher,
)
if fair_turn_changes != 1:
    raise SystemExit(f"expected one GPU_UPLOADS_PER_ARENA_TURN declaration, found {fair_turn_changes}")
write(dispatcher_rel, dispatcher)

# V38-B: bounded priority bursts for worker-result installation.
# Urgent player edits still lead, but sustained edits cannot indefinitely defer
# ordinary terrain meshes already waiting in the result queue.
engine_source_dir = Path(__file__).resolve().parent / "engine"
result_policy = (engine_source_dir / "WorkerResultInstallPolicy.java").read_text()
policy_rel = "game/src/main/java/net/minecraft/client/renderer/chunk/WorkerResultInstallPolicy.java"
write(policy_rel, result_policy)

dispatcher = replace_once(
    dispatcher,
    '''   private final ArrayDeque<SectionRenderDispatcher.WorkerResult> workerResultQueue = new ArrayDeque<>();''',
    '''   private final WorkerResultInstallPolicy<SectionRenderDispatcher.WorkerResult> workerResultInstallPolicy =
      new WorkerResultInstallPolicy<>(WorkerResultInstallPolicy.DEFAULT_MAX_PRIORITY_BURST);''',
    "constant-time worker-result lanes field",
)
dispatcher = dispatcher.replace("import java.util.ArrayDeque;" + chr(10), "")

dispatcher = replace_once(
    dispatcher,
    '''   private static final class WorkerResult {
      final int jobId;
      final byte @Nullable [] blob;
      final boolean error;
      final @Nullable String message;

      WorkerResult(final int jobId, final byte @Nullable [] blob, final boolean error, final @Nullable String message) {
         this.jobId = jobId;
         this.blob = blob;
         this.error = error;
         this.message = message;
      }
   }''',
    '''   private static final class WorkerResult implements WorkerResultInstallPolicy.PriorityResult {
      final int jobId;
      final byte @Nullable [] blob;
      final boolean error;
      final @Nullable String message;
      final boolean priority;

      WorkerResult(final int jobId, final byte @Nullable [] blob, final boolean error,
            final @Nullable String message, final boolean priority) {
         this.jobId = jobId;
         this.blob = blob;
         this.error = error;
         this.message = message;
         this.priority = priority;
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
   }''',
    "WorkerResult priority snapshot",
)

dispatcher = replace_once(
    dispatcher,
    '''         SectionRenderDispatcher.WorkerResult result = new SectionRenderDispatcher.WorkerResult(jobId, blob, error, message);
         SectionRenderDispatcher.RenderSection.CompileTask task = this.workerInFlight.get(jobId);
         if (task != null && task.playerPriority()) {
            this.workerResultQueue.addFirst(result);
         } else {
            this.workerResultQueue.addLast(result);
         }''',
    '''         SectionRenderDispatcher.RenderSection.CompileTask task = this.workerInFlight.get(jobId);
         boolean priority = task != null && task.playerPriority();
         SectionRenderDispatcher.WorkerResult result =
            new SectionRenderDispatcher.WorkerResult(jobId, blob, error, message, priority);
         this.workerResultInstallPolicy.enqueue(result);''',
    "enqueue priority snapshot",
)

dispatcher = replace_once(
    dispatcher,
    '''            if (!capped) {
               wr = this.workerResultQueue.poll();
            } else {''',
    '''            if (!capped) {
               wr = this.workerResultInstallPolicy.poll();
            } else {''',
    "constant-time successful worker-result poll",
)

# Replace the old linear iterator-based error bypass with an O(1) dedicated lane.
dispatcher, error_lane_changes = re.subn(
    r"(?s)java\.util\.Iterator<SectionRenderDispatcher\.WorkerResult> it = this\.workerResultQueue\.iterator\(\);.*?if \(wr == null\) \{\s*return;[^\n]*\n\s*\}",
    "wr = this.workerResultInstallPolicy.pollError();\n               if (wr == null) {\n                  return; // no cheap errors — defer the remaining results to next frame\n               }",
    dispatcher,
    count=1,
)
if error_lane_changes != 1:
    raise SystemExit(f"expected one worker-result error iterator to replace, found {error_lane_changes}")

dispatcher = replace_once(
    dispatcher,
    '''      synchronized (this.workerResultQueue) {
         this.workerResultQueue.clear();
      }
      if (this.meshReconstructBuffers != null) {''',
    '''      synchronized (this.workerResultInstallPolicy) {
         this.workerResultInstallPolicy.clear();
         this.workerResultInstallPolicy.reset();
      }
      if (this.meshReconstructBuffers != null) {''',
    "clear constant-time worker-result lanes on dispose",
)

# All queue access (enqueue, drain, counters, and disposal) shares the same monitor.
dispatcher = dispatcher.replace("synchronized (this.workerResultQueue)", "synchronized (this.workerResultInstallPolicy)")
dispatcher = dispatcher.replace("this.workerResultQueue.isEmpty()", "this.workerResultInstallPolicy.isEmpty()")
dispatcher = dispatcher.replace("this.workerResultQueue.size()", "this.workerResultInstallPolicy.size()")
if "workerResultQueue" in dispatcher:
    raise SystemExit("legacy workerResultQueue reference remains after constant-time lane migration")
write(dispatcher_rel, dispatcher)

# V38-L: retain sparse tint row capacity in the bounded two-entry snapshot scratch pool.
sparse_tint_helper_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SparseTintRowBuffer.java"
write(sparse_tint_helper_rel, (engine_source_dir / "SparseTintRowBuffer.java").read_text())

sparse_tint_test_rel = "tools/v37-gpu-upload-budget-tests/SparseTintRowBufferTest.java"
write(sparse_tint_test_rel, (engine_source_dir / "SparseTintRowBufferTest.java").read_text())
with tempfile.TemporaryDirectory(prefix="sparse-tint-row-buffer-") as temp_dir:
    sparse_tint_helper_path = ROOT / sparse_tint_helper_rel
    sparse_tint_test_path = ROOT / sparse_tint_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(sparse_tint_helper_path), str(sparse_tint_test_path)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "SparseTintRowBufferTest"], check=True)

# V38-E: packed-light scratch arrays are filled sequentially, so the even cell can
# overwrite each packed byte and the odd cell can set its high nibble without pre-clearing.
section_snapshot_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshot.java"
section_snapshot = read(section_snapshot_rel)
section_snapshot = replace_once(
    section_snapshot,
    """\tpublic int[][] sparseTintValues;""",
    """\tpublic int[][] sparseTintValues;
\t/** Active value count for each sparse tint row; backing rows may have spare capacity. */
\tpublic int[] sparseTintValueCounts;""",
    "add active sparse tint row counts",
)
write(section_snapshot_rel, section_snapshot)

packed_light_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/PackedLightNibbles.java"
packed_light_source = (engine_source_dir / "PackedLightNibbles.java").read_text()
write(packed_light_rel, packed_light_source)

snapshot_builder_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshotBuilder.java"
snapshot_builder = read(snapshot_builder_rel)
snapshot_builder = replace_once(
    snapshot_builder,
    "int cell = 0;",
    """BlockState lastTintState = null;
		List<BlockTintSource> lastTintSources = java.util.Collections.emptyList();
		int cell = 0;""",
    "create one-entry tint-source identity cache",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "List<BlockTintSource> sources = blockColors.getTintSources(state);",
    """if (state != lastTintState) {
							lastTintState = state;
							lastTintSources = blockColors.getTintSources(state);
						}
						List<BlockTintSource> sources = lastTintSources;""",
    "reuse tint-source list for consecutive identical block states",
)
snapshot_builder = snapshot_builder.replace("int nb = cell >> 1;", "")
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\t\tArrays.fill(this.blockLight, (byte) 0);
\t\t\tArrays.fill(this.skyLight, (byte) 0);
""",
    "",
    "remove redundant packed-light array clears",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\t\tArrays.fill(this.biomeQuartIds, 0);
\t\t\tArrays.fill(this.sparseTints, null);
""",
    "",
    "remove redundant biome and sparse-tint scratch resets",
)
snapshot_builder, light_writer_changes = re.subn(
    r"if \(\(cell & 1\) == 0\) \{\s*blockLight\[nb\] \|= \(byte\) bl;\s*skyLight\[nb\] \|= \(byte\) sl;\s*\} else \{\s*blockLight\[nb\] \|= \(byte\) \(bl << 4\);\s*skyLight\[nb\] \|= \(byte\) \(sl << 4\);\s*\}",
    "PackedLightNibbles.write(blockLight, skyLight, cell, bl, sl);",
    snapshot_builder,
    count=1,
)
if light_writer_changes != 1:
    raise SystemExit(f"expected one packed-light writer to replace, found {light_writer_changes}")
# Reuse row backing capacity across jobs; the active count keeps stale tail values invisible.
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\tfinal int[][] sparseTints = new int[SectionSnapshot.TINT_RESOLVER_COUNT][];""",
    """\t\tfinal int[][] sparseTints = new int[SectionSnapshot.TINT_RESOLVER_COUNT][];
\t\tfinal int[] sparseTintValueCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT];""",
    "add reusable sparse tint active counts",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """SectionSnapshot.TINT_MASK_BYTES * SectionSnapshot.TINT_RESOLVER_COUNT
\t\t\t\t+ SectionSnapshot.BIOME_QUART_CELLS * Integer.BYTES""",
    """SectionSnapshot.TINT_MASK_BYTES * SectionSnapshot.TINT_RESOLVER_COUNT
\t\t\t\t+ SectionSnapshot.TINT_RESOLVER_COUNT * Integer.BYTES
\t\t\t\t+ SectionSnapshot.BIOME_QUART_CELLS * Integer.BYTES""",
    "account for active sparse tint counts in fixed scratch bytes",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\ts.sparseTintValues = this.sparseTints;""",
    """\t\ts.sparseTintValues = this.sparseTints;
\t\ts.sparseTintValueCounts = this.sparseTintValueCounts;""",
    "bind sparse tint active counts",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\tArrays.fill(scratch.sparseTints, null);""",
    """\t\tsnapshot.sparseTintValues = null;
\t\tsnapshot.sparseTintValueCounts = null;""",
    "release snapshot aliases while retaining scratch row capacity",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\t\tsparseTints[r] = captureTintValues(tintMask[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ);""",
    """\t\t\tsparseTints[r] = captureTintValues(tintMask[r], region, pos, TINT_RESOLVERS[r],
\t\t\t\t\tvolOriginX, volOriginY, volOriginZ, sparseTints[r], scratch.sparseTintValueCounts, r);""",
    "capture into reusable tint row",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\t\tint[] row = new int[count];
\t\t\tint next = 0;""",
    """\t\t\tint[] row = SparseTintRowBuffer.ensureCapacity(reusableRow, count);
\t\t\tint next = 0;""",
    "grow sparse tint row only when capacity is insufficient",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\tstatic int[] captureTintValues(final byte[] mask, final BlockAndTintGetter region, final BlockPos.MutableBlockPos pos,
\t\t\tfinal ColorResolver resolver, final int volOriginX, final int volOriginY, final int volOriginZ) {""",
    """\tstatic int[] captureTintValues(final byte[] mask, final BlockAndTintGetter region, final BlockPos.MutableBlockPos pos,
\t\t\tfinal ColorResolver resolver, final int volOriginX, final int volOriginY, final int volOriginZ,
\t\t\tfinal int[] reusableRow, final int[] countOut, final int countIndex) {""",
    "accept reusable row and active count slot",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\tif (count == 0) {
\t\t\treturn EMPTY_TINTS;
\t\t}""",
    """\t\tcountOut[countIndex] = count;
\t\tif (count == 0) {
\t\t\treturn reusableRow == null ? EMPTY_TINTS : reusableRow;
\t\t}""",
    "retain empty rows and publish their active count",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\treturn row;
\t}""",
    """\t\treturn row;
\t}""",
    "verify sparse tint writer return",
)
write(snapshot_builder_rel, snapshot_builder)

# V38-I: bind snapshot backing arrays once per region load instead of following
# the snap object on each block-state and packed-light query.
worker_region_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/WorkerRenderSectionRegion.java"
worker_region = read(worker_region_rel)
worker_region = replace_once(
    worker_region,
    """\tprivate SectionSnapshot snap;
\tprivate final BlockState air;""",
    """\tprivate SectionSnapshot snap;
\tprivate int[] blockStateIndices;
\tprivate byte[] blockLightNibbles;
\tprivate byte[] skyLightNibbles;
\tprivate int[][] tintValues;
\tprivate final BlockState air;""",
    "add cached snapshot array views",
)
worker_region = replace_once(
    worker_region,
    """\t\tthis.snap = snap;
\t\tint[] palette = snap.blockStatePalette;""",
    """\t\tthis.snap = snap;
\t\tthis.blockStateIndices = snap.blockStateIndices;
\t\tthis.blockLightNibbles = snap.blockLightNibbles;
\t\tthis.skyLightNibbles = snap.skyLightNibbles;
\t\tthis.tintValues = snap.tints;
\t\tint[] palette = snap.blockStatePalette;""",
    "bind snapshot array views on region load",
)
worker_region = replace_once(
    worker_region,
    """\t\tthis.snap = null;
\t\tthis.cardinal = null;""",
    """\t\tthis.snap = null;
\t\tthis.blockStateIndices = null;
\t\tthis.blockLightNibbles = null;
\t\tthis.skyLightNibbles = null;
\t\tthis.tintValues = null;
\t\tthis.cardinal = null;""",
    "release cached snapshot array views on region clear",
)
worker_region = worker_region.replace("this.snap.blockStateIndices", "this.blockStateIndices")
worker_region = worker_region.replace("this.snap.skyLightNibbles", "this.skyLightNibbles")
worker_region = worker_region.replace("this.snap.blockLightNibbles", "this.blockLightNibbles")
worker_region = worker_region.replace("this.snap.tints", "this.tintValues")
write(worker_region_rel, worker_region)

# V38-K: MeshResultCodec's layer set is fixed; avoid allocating two temporary
# per-result arrays just to carry MeshData and ByteBuffer references between passes.
result_codec_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshResultCodec.java"
result_codec = read(result_codec_rel)
result_codec = replace_once(
    result_codec,
    """\t\tint[] tintCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT];""",
    """\t\tif (sparseTints && s.sparseTintValueCounts != null
\t\t\t\t&& s.sparseTintValueCounts.length != SectionSnapshot.TINT_RESOLVER_COUNT) {
\t\t\tthrow new IllegalArgumentException("sparseTintValueCounts must be " + SectionSnapshot.TINT_RESOLVER_COUNT + " rows");
\t\t}
\t\tint[] tintCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT];""",
    "validate sparse tint active-count array dimension",
)
result_codec = replace_once(
    result_codec,
    """\t\t\tif (s.sparseTintValues[r] == null || s.sparseTintValues[r].length != tintCounts[r]) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValues[" + r + "] must be " + tintCounts[r] + " values");
\t\t\t}""",
    """\t\t\tint activeCount = s.sparseTintValueCounts == null
\t\t\t\t\t? (s.sparseTintValues[r] == null ? -1 : s.sparseTintValues[r].length)
\t\t\t\t\t: s.sparseTintValueCounts[r];
\t\t\tif (s.sparseTintValues[r] == null || activeCount != tintCounts[r]
\t\t\t\t\t|| s.sparseTintValues[r].length < activeCount) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValues[" + r + "] must contain " + tintCounts[r] + " active values");
\t\t\t}""",
    "validate active tint values independently of backing capacity",
)
result_codec = replace_once(
    result_codec,
    """\t\tMeshData[] meshes = new MeshData[LAYERS.length];
\t\tByteBuffer[] vertexBuffers = new ByteBuffer[LAYERS.length];
\t\tint totalBytes = 6 + 8;
\t\tfor (int i = 0; i < LAYERS.length; ++i) {
\t\t\tMeshData mesh = results.renderedLayers.get(LAYERS[i]);
\t\t\tmeshes[i] = mesh;
\t\t\tif (mesh != null) {
\t\t\t\tlayerMask |= (1 << i);
\t\t\t\tByteBuffer vertex = mesh.vertexBuffer();
\t\t\t\tvertexBuffers[i] = vertex;
\t\t\t\t// The receiver regenerates translucent indices from vertex positions using its
\t\t\t\t// current camera sorting. Sending the worker's stale sorted indices is dead payload.
\t\t\t\ttotalBytes += 18 + vertex.remaining();
\t\t\t}
\t\t}""",
    """\t\tint totalBytes = 6 + 8;
\t\tfor (int i = 0; i < LAYERS.length; ++i) {
\t\t\tMeshData mesh = results.renderedLayers.get(LAYERS[i]);
\t\t\tif (mesh != null) {
\t\t\t\tlayerMask |= (1 << i);
\t\t\t\t// The result slice exposes its byte length without creating a ByteBuffer view.
\t\t\t\t// The actual view is acquired only once, when the output bytes are written.
\t\t\t\ttotalBytes += 18 + mesh.vertexBufferSlice().size();
\t\t\t}
\t\t}""",
    "remove per-result mesh and vertex-buffer arrays",
)
result_codec = replace_once(
    result_codec,
    """\t\t\tMeshData mesh = meshes[i];""",
    """\t\t\tMeshData mesh = results.renderedLayers.get(LAYERS[i]);""",
    "look up each mesh during output pass",
)
result_codec = replace_once(
    result_codec,
    """\t\t\tpos = putBuffer(out, pos, vertexBuffers[i]);""",
    """\t\t\tpos = putBuffer(out, pos, mesh.vertexBuffer());""",
    "obtain one vertex buffer view during output",
)
write(result_codec_rel, result_codec)

# Compile/run the tint-source identity-cache regression.
tint_cache_test_rel = "tools/v37-gpu-upload-budget-tests/TintSourceIdentityCacheTest.java"
tint_cache_test = (engine_source_dir / "TintSourceIdentityCacheTest.java").read_text()
write(tint_cache_test_rel, tint_cache_test)
with tempfile.TemporaryDirectory(prefix="tint-source-cache-") as temp_dir:
    tint_cache_test_path = ROOT / tint_cache_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(tint_cache_test_path)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "TintSourceIdentityCacheTest"], check=True)

# Compile/run the exact packer deployed into the source handoff.
packed_light_test_rel = "tools/v37-gpu-upload-budget-tests/PackedLightNibblesTest.java"
packed_light_test = (engine_source_dir / "PackedLightNibblesTest.java").read_text()
write(packed_light_test_rel, packed_light_test)
with tempfile.TemporaryDirectory(prefix="packed-light-nibbles-") as temp_dir:
    packed_light_source_path = ROOT / packed_light_rel
    packed_light_test_path = ROOT / packed_light_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(packed_light_source_path), str(packed_light_test_path)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "PackedLightNibblesTest"], check=True)

# Compile/run an isolated deterministic test against the exact policy class written above.
policy_test_rel = "tools/v37-gpu-upload-budget-tests/WorkerResultInstallPolicyTest.java"
policy_test = (engine_source_dir / "WorkerResultInstallPolicyTest.java").read_text()
write(policy_test_rel, policy_test)

with tempfile.TemporaryDirectory(prefix="mesh-result-install-policy-") as temp_dir:
    policy_source = ROOT / policy_rel
    test_source = ROOT / policy_test_rel
    subprocess.run(["javac", "-d", temp_dir, str(policy_source), str(test_source)], check=True)
    subprocess.run(["java", "-cp", temp_dir, "WorkerResultInstallPolicyTest"], check=True)



# 4. Update the fake backend and tests to exercise real incremental state transitions.
stub_rel = "tools/v37-gpu-upload-budget-tests/stubs/com/mojang/blaze3d/vertex/StagingBuffer.java"
stub = r'''package com.mojang.blaze3d.vertex;
import com.mojang.blaze3d.buffers.GpuBuffer;
import java.nio.ByteBuffer;

public class StagingBuffer {
   private int liveHandles;
   private int copies;
   private long copiedBytes;
   private boolean failNextCopy;
   private long lastSourceOffset;
   private long lastDestinationOffset;

   public BufferHandle tryAppend(ByteBuffer buffer) {
      liveHandles++;
      return new BufferHandle(this, buffer.remaining());
   }

   public int copyAlignment() { return 1; }
   public Uploader startUploading() { return new Uploader(); }
   public int liveHandles() { return liveHandles; }
   public int copies() { return copies; }
   public long copiedBytes() { return copiedBytes; }
   public long lastSourceOffset() { return lastSourceOffset; }
   public long lastDestinationOffset() { return lastDestinationOffset; }
   public void failNextCopy() { failNextCopy = true; }

   public class BufferHandle implements AutoCloseable {
      final long n;
      boolean closed;
      final StagingBuffer parent;
      public BufferHandle(StagingBuffer parent, long n) { this.parent = parent; this.n = n; }
      public long size() { return n; }
      public void close() {
         if (!closed) {
            closed = true;
            parent.liveHandles--;
         }
      }
   }

   public class Uploader implements AutoCloseable {
      public void checkValidFor(StagingBuffer staging) {
         if (staging != StagingBuffer.this) throw new IllegalArgumentException();
      }
      public void copyTo(BufferHandle handle, GpuBuffer buffer, long destinationOffset) {
         copyTo(handle, buffer, destinationOffset, 0L, handle.size());
      }
      public void copyTo(BufferHandle handle, GpuBuffer buffer, long destinationOffset,
            long sourceOffset, long copySize) {
         if (handle.closed || sourceOffset < 0L || copySize < 0L
               || sourceOffset + copySize > handle.size()) throw new IllegalArgumentException();
         if (failNextCopy) {
            failNextCopy = false;
            throw new IllegalStateException("simulated staging-copy failure");
         }
         copies++;
         copiedBytes += copySize;
         lastSourceOffset = sourceOffset;
         lastDestinationOffset = destinationOffset;
      }
      public void close() {}
   }
}
'''
write(stub_rel, stub)

# The existing budget suite must now reject oversized whole allocations; progress is provided by slices.
budget_test_rel = "tools/v37-gpu-upload-budget-tests/GpuUploadBudgetTest.java"
budget_test = read(budget_test_rel)
old_oversize_test = '''      GpuUploadBudget oversized = new GpuUploadBudget(1024L, 4);
      check(oversized.canUpload(8192L), "oversized first allocation always progresses");
      oversized.recordUpload(8192L);
      check(!oversized.canUpload(1L), "oversized first allocation exhausts byte allowance");
      check(oversized.isExhausted(), "oversized first allocation reports exhausted");'''
new_oversize_test = '''      GpuUploadBudget oversized = new GpuUploadBudget(1024L, 4);
      check(!oversized.canUpload(8192L), "oversized whole allocation is rejected");
      check(oversized.canUpload(1024L), "bounded first slice fits the strict byte allowance");
      oversized.recordUpload(1024L);
      check(!oversized.canUpload(1L), "bounded slice exhausts byte allowance");
      check(oversized.isExhausted(), "strict byte allowance reports exhausted");
      check(oversized.remainingBytes() == 0L, "remaining bytes report zero at the limit");
      check(oversized.remainingAllocations() == 3, "remaining copy operations are exposed");'''
budget_test = replace_once(budget_test, old_oversize_test, new_oversize_test, "strict oversized budget test")
write(budget_test_rel, budget_test)

# Replace the V37 whole-mesh fixture with strict-budget incremental expectations.
actual_test_rel = "tools/v37-gpu-upload-budget-tests/ActualUberGpuBufferTest.java"
actual_test = r'''import com.mojang.blaze3d.vertex.*;
import com.mojang.blaze3d.systems.GpuDevice;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;

public final class ActualUberGpuBufferTest {
   static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }
   static ByteBuffer bytes(int n) { return ByteBuffer.allocate(n); }

   public static void main(String[] args) {
      StagingBuffer staging = new StagingBuffer();
      UberGpuBuffer<String> arena = new UberGpuBuffer<>("test", 1, 16*1024*1024, 1, staging);
      GpuDevice device = new GpuDevice();
      List<String> uploaded = new ArrayList<>();
      check(arena.addAllocation("A", uploaded::add, bytes(4*1024*1024)), "stage A");
      check(arena.addAllocation("B", uploaded::add, bytes(3*1024*1024)), "stage B");
      check(arena.addAllocation("C", uploaded::add, bytes(1*1024*1024)), "stage C");
      check(arena.addAllocation("D", uploaded::add, bytes(1*1024*1024)), "stage D");

      GpuUploadBudget frame1 = new GpuUploadBudget(5L*1024*1024, 2);
      try (StagingBuffer.Uploader uploader=staging.startUploading()) {
         arena.uploadStagedAllocations(device,uploader,frame1);
      }
      check(frame1.uploadedBytes()==5L*1024*1024, "first frame stays inside byte budget");
      check(frame1.uploadedAllocations()==2, "first frame stays inside copy-count budget");
      check(arena.eaglerStagedAllocationCount()==3, "partial and deferred source records remain queued");
      check(staging.liveHandles()==3, "all deferred sources retain their staging handles");

      GpuUploadBudget frame2 = new GpuUploadBudget(5L*1024*1024, 2);
      try (StagingBuffer.Uploader uploader=staging.startUploading()) {
         arena.uploadStagedAllocations(device,uploader,frame2);
      }
      check(arena.eaglerStagedAllocationCount()==1, "copy-count cap defers the final small mesh");
      check(staging.liveHandles()==1, "final deferred staging handle remains live");

      GpuUploadBudget frame3 = new GpuUploadBudget(5L*1024*1024, 2);
      try (StagingBuffer.Uploader uploader=staging.startUploading()) {
         arena.uploadStagedAllocations(device,uploader,frame3);
      }
      check(arena.eaglerStagedAllocationCount()==0, "third frame drains the last staged mesh");
      check(staging.liveHandles()==0, "completed staging handles are released");
      check(uploaded.size()==4, "each live allocation callback fires exactly once");

      int callbacksBeforeCancel = uploaded.size();
      check(arena.addAllocation("cancel", uploaded::add, bytes(1024*1024)), "stage cancelled entry");
      arena.removeAllocation("cancel");
      try (StagingBuffer.Uploader uploader=staging.startUploading()) {
         arena.uploadStagedAllocations(device,uploader,new GpuUploadBudget(0,1));
      }
      check(arena.eaglerStagedAllocationCount()==0, "cancelled entry is reclaimed without upload budget");
      check(staging.liveHandles()==0, "cancelled handle is released");
      check(uploaded.size()==callbacksBeforeCancel, "cancelled entry callback is not invoked");

      StagingBuffer fairStaging = new StagingBuffer();
      UberGpuBuffer<String> busy = new UberGpuBuffer<>("busy",1,16*1024*1024,1,fairStaging);
      UberGpuBuffer<String> other = new UberGpuBuffer<>("other",1,16*1024*1024,1,fairStaging);
      List<String> fairUploads = new ArrayList<>();
      for (int i=0;i<4;i++) {
         check(busy.addAllocation("busy"+i,fairUploads::add,bytes(1024)), "stage busy lane");
         check(other.addAllocation("other"+i,fairUploads::add,bytes(1024)), "stage other lane");
      }
      GpuUploadBudget fairBudget = new GpuUploadBudget(1024*1024,8);
      try (StagingBuffer.Uploader uploader=fairStaging.startUploading()) {
         busy.uploadStagedAllocations(device,uploader,fairBudget,1);
         other.uploadStagedAllocations(device,uploader,fairBudget,1);
      }
      check(fairUploads.size()==2, "one copy from each active arena");
      check(fairUploads.get(0).startsWith("busy") && fairUploads.get(1).startsWith("other"),
         "second arena receives service before the first arena drains");
      System.out.println("ActualUberGpuBufferTest PASS strictBudget=true partialProgress=true");
   }
}
'''
write(actual_test_rel, actual_test)

# A focused test compiles the actual UberGpuBuffer against a fake staging backend.
progressive_test_rel = "tools/v37-gpu-upload-budget-tests/ProgressiveUploadTest.java"
progressive_test = r'''import com.mojang.blaze3d.vertex.*;
import com.mojang.blaze3d.systems.GpuDevice;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;

public final class ProgressiveUploadTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static ByteBuffer bytes(int size) {
      return ByteBuffer.allocate(size);
   }

   public static void main(String[] args) {
      StagingBuffer staging = new StagingBuffer();
      UberGpuBuffer<String> arena = new UberGpuBuffer<>("progressive", 1, 16 * 1024 * 1024, 1, staging);
      GpuDevice device = new GpuDevice();
      List<String> callbacks = new ArrayList<>();

      check(arena.addAllocation("section", callbacks::add, bytes(1024 * 1024)), "stage initial mesh");
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, GpuUploadBudget.unbounded());
      }
      TlsfAllocator.Allocation oldMesh = arena.getAllocation("section");
      check(oldMesh != null, "initial mesh is live");

      int callbacksBeforeReplacement = callbacks.size();
      check(arena.addAllocation("section", callbacks::add, bytes(5 * 1024 * 1024)), "stage large replacement");

      GpuUploadBudget frameOne = new GpuUploadBudget(2L * 1024 * 1024, 4);
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, frameOne, 8);
      }
      check(frameOne.uploadedBytes() == 2L * 1024 * 1024, "first frame uploads only its slice budget");
      check(arena.getAllocation("section") == oldMesh, "old mesh stays live after first partial slice");
      check(arena.eaglerPartialUploadCount() == 1, "partial upload remains represented in queue");
      check(staging.liveHandles() == 1, "source staging handle remains live across frames");
      check(callbacks.size() == callbacksBeforeReplacement, "replacement callback waits for final slice");

      GpuUploadBudget frameTwo = new GpuUploadBudget(2L * 1024 * 1024, 4);
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, frameTwo, 8);
      }
      check(arena.getAllocation("section") == oldMesh, "old mesh stays live after second partial slice");
      check(arena.eaglerStagedBytes() == 1024L * 1024, "staged-byte telemetry reports remaining bytes");

      GpuUploadBudget frameThree = new GpuUploadBudget(2L * 1024 * 1024, 4);
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, frameThree, 8);
      }
      TlsfAllocator.Allocation newMesh = arena.getAllocation("section");
      check(newMesh != null && newMesh != oldMesh, "new mesh swaps in only after final slice");
      check(frameThree.uploadedBytes() == 1024L * 1024, "last frame uploads only the tail");
      check(arena.eaglerStagedAllocationCount() == 0, "completed staged entry is removed");
      check(staging.liveHandles() == 0, "staging handle closes exactly after completion");
      check(callbacks.size() == callbacksBeforeReplacement + 1, "replacement callback fires exactly once");
      check(staging.copies() == 4, "one initial upload plus three progressive copies");
      check(staging.copiedBytes() == 6L * 1024 * 1024, "all source bytes copied exactly once");

      // Cancellation after an initial slice releases its staging and pending-allocation ownership.
      check(arena.addAllocation("cancel", callbacks::add, bytes(4 * 1024 * 1024)), "stage cancellable mesh");
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(1024 * 1024, 4), 8);
      }
      check(arena.eaglerPartialUploadCount() == 1, "cancellable mesh has a pending first slice");
      int beforeCancelCallbacks = callbacks.size();
      arena.removeAllocation("cancel");
      try (StagingBuffer.Uploader uploader = staging.startUploading()) {
         arena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(0, 1), 8);
      }
      check(arena.eaglerStagedAllocationCount() == 0, "cancelled staged entry is reclaimed without GPU budget");
      check(staging.liveHandles() == 0, "cancelled staging handle is released");
      check(callbacks.size() == beforeCancelCallbacks, "cancelled upload does not fire callback");

      // A cancelled key behind an unserviceable key must still release its staging handle.
      StagingBuffer cleanupStaging = new StagingBuffer();
      UberGpuBuffer<String> cleanupArena =
         new UberGpuBuffer<>("cleanup-round-robin", 1, 16 * 1024 * 1024, 1, cleanupStaging);
      check(cleanupArena.addAllocation("cleanup-A", null, bytes(2 * 1024 * 1024)),
         "stage first cleanup mesh");
      check(cleanupArena.addAllocation("cleanup-B", null, bytes(2 * 1024 * 1024)),
         "stage blocked cleanup mesh");
      check(cleanupArena.addAllocation("cleanup-C", null, bytes(2 * 1024 * 1024)),
         "stage cancelled cleanup mesh");
      try (StagingBuffer.Uploader uploader = cleanupStaging.startUploading()) {
         cleanupArena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(1024 * 1024, 1), 4);
      }
      check(cleanupArena.eaglerStagedAllocationCount() == 3,
         "round-robin cleanup test leaves three staged entries");
      cleanupArena.removeAllocation("cleanup-C");
      try (StagingBuffer.Uploader uploader = cleanupStaging.startUploading()) {
         cleanupArena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(0, 1), 4);
      }
      check(cleanupArena.eaglerStagedAllocationCount() == 2,
         "cancelled entry behind blocked uploads is reclaimed without GPU budget");
      check(cleanupStaging.liveHandles() == 2,
         "only the two non-cancelled staging handles remain live");

      // A failed GPU copy must requeue its staged mesh instead of orphaning it.
      StagingBuffer failureStaging = new StagingBuffer();
      UberGpuBuffer<String> failureArena =
         new UberGpuBuffer<>("failure-round-robin", 1, 16 * 1024 * 1024, 1, failureStaging);
      List<String> failureCallbacks = new ArrayList<>();
      check(failureArena.addAllocation("failure-A", failureCallbacks::add, bytes(1024)),
         "stage first failure-recovery mesh");
      check(failureArena.addAllocation("failure-B", failureCallbacks::add, bytes(1024)),
         "stage second failure-recovery mesh");
      failureStaging.failNextCopy();
      boolean copyFailed = false;
      try (StagingBuffer.Uploader uploader = failureStaging.startUploading()) {
         failureArena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(4096, 2), 2);
      } catch (IllegalStateException expected) {
         copyFailed = true;
      }
      check(copyFailed, "injected staging copy failure is observed");
      check(failureArena.eaglerStagedAllocationCount() == 2,
         "copy failure retains both staged records");
      for (int frame = 0; frame < 2; ++frame) {
         try (StagingBuffer.Uploader uploader = failureStaging.startUploading()) {
            failureArena.uploadStagedAllocations(device, uploader, new GpuUploadBudget(4096, 2), 2);
         }
      }
      check(failureArena.eaglerStagedAllocationCount() == 0,
         "failed and subsequent staged uploads drain after recovery");
      check(failureCallbacks.size() == 2, "each recovered mesh callback fires once");

      // Two large meshes in the same arena must both receive a slice within two turns.
      // A fixed-start map iterator repeatedly services the same first entry and fails this test.
      StagingBuffer roundRobinStaging = new StagingBuffer();
      UberGpuBuffer<String> roundRobinArena =
         new UberGpuBuffer<>("round-robin", 1, 16 * 1024 * 1024, 1, roundRobinStaging);
      List<String> roundRobinCallbacks = new ArrayList<>();
      check(roundRobinArena.addAllocation("mesh-A", roundRobinCallbacks::add, bytes(2 * 1024 * 1024)),
         "stage first round-robin mesh");
      check(roundRobinArena.addAllocation("mesh-B", roundRobinCallbacks::add, bytes(2 * 1024 * 1024)),
         "stage second round-robin mesh");

      for (int turn = 1; turn <= 2; ++turn) {
         GpuUploadBudget turnBudget = new GpuUploadBudget(1024 * 1024, 1);
         try (StagingBuffer.Uploader uploader = roundRobinStaging.startUploading()) {
            roundRobinArena.uploadStagedAllocations(device, uploader, turnBudget, 4);
         }
         check(turnBudget.uploadedAllocations() == 1, "one mesh slice is copied per round-robin turn");
         check(roundRobinArena.eaglerPartialUploadCount() == turn,
            "each turn advances a different staged mesh before either consumes the whole arena budget");
      }

      // Finish the remaining slices and assert both replacements complete exactly once.
      for (int turn = 0; turn < 2; ++turn) {
         GpuUploadBudget turnBudget = new GpuUploadBudget(1024 * 1024, 1);
         try (StagingBuffer.Uploader uploader = roundRobinStaging.startUploading()) {
            roundRobinArena.uploadStagedAllocations(device, uploader, turnBudget, 4);
         }
      }
      check(roundRobinArena.eaglerStagedAllocationCount() == 0,
         "round-robin arena drains both staged meshes");
      check(roundRobinCallbacks.size() == 2, "both round-robin mesh callbacks fire once");
      check(roundRobinArena.getAllocation("mesh-A") != null
         && roundRobinArena.getAllocation("mesh-B") != null,
         "both round-robin mesh replacements become live");

      System.out.println("ProgressiveUploadTest PASS copies=" + staging.copies()
         + " copiedBytes=" + staging.copiedBytes()
         + " perArenaRoundRobin=true");
   }
}
'''
write(progressive_test_rel, progressive_test)

runner_rel = "tools/v37-gpu-upload-budget-tests/run-tests.sh"
runner = read(runner_rel)
runner = replace_once(
    runner,
    '''  "$ROOT/tools/v37-gpu-upload-budget-tests/ActualUberGpuBufferTest.java"''',
    '''  "$ROOT/tools/v37-gpu-upload-budget-tests/ActualUberGpuBufferTest.java" \\
  "$ROOT/tools/v37-gpu-upload-budget-tests/ProgressiveUploadTest.java"''',
    "include progressive upload test in javac command",
)
runner = replace_once(
    runner,
    '''java -cp "$TMP" ActualUberGpuBufferTest
python3''',
    '''java -cp "$TMP" ActualUberGpuBufferTest
java -cp "$TMP" ProgressiveUploadTest
python3''',
    "run progressive upload test",
)
write(runner_rel, runner)

# Keep source guards aligned with the intended V38 contract rather than V37's oversized exception.
guards_rel = "tools/v37-gpu-upload-budget-tests/source-guards.py"
guards = r'''#!/usr/bin/env python3
from pathlib import Path
import re

root = Path(__file__).resolve().parents[2]
budget = (root / "game/src/main/java/com/mojang/blaze3d/vertex/GpuUploadBudget.java").read_text()
staging = (root / "game/src/main/java/com/mojang/blaze3d/vertex/StagingBuffer.java").read_text()
uber = (root / "game/src/main/java/com/mojang/blaze3d/vertex/UberGpuBuffer.java").read_text()
dispatcher = (root / "game/src/main/java/net/minecraft/client/renderer/chunk/SectionRenderDispatcher.java").read_text()
result_codec = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshResultCodec.java").read_text()
snapshot_builder = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshotBuilder.java").read_text()
worker_region = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/WorkerRenderSectionRegion.java").read_text()

assert "if (this.uploadedAllocations == 0)" not in budget, "first-copy oversized exception must remain removed"
assert "remainingBytes()" in budget and "remainingAllocations()" in budget, "strict budget must expose remaining allowance"
assert "copyAlignment()" in staging, "staging backends must declare GPU-copy alignment"
assert "tryAppendOverflow" in staging and "maxOverflowBytes" in staging, "bounded CPU staging overflow is missing"
assert "copyOverflowTo" in staging, "CPU overflow copy path is missing"
assert "MemoryUtil.memFree(this.overflowBuffer)" in staging, "CPU overflow native memory must be released on close"
assert "this.overflowBuffer = null" in staging, "closed CPU overflow arena must drop its retained direct-buffer reference"
assert "public void copyTo(final StagingBuffer.BufferHandle srcBuffer, final GpuBuffer dstBuffer," in staging, "subrange staging copy overload missing"
assert "staged.uploadedBytes" in uber, "progressive cursor missing"
assert "staged.pendingAllocation" in uber, "replacement allocation must remain private until complete"
assert "this.freeAllocation(key);" in uber, "completed replacement must retire previous live allocation"
assert "eaglerPartialUploadCount()" in uber, "partial upload telemetry missing"
assert "eaglerOldestPendingUploadAgeFrames()" in uber, "pending age telemetry missing"
assert "eaglerOldestPendingUploadBytes()" in uber, "oldest remaining-byte telemetry missing"
assert "GPU_UPLOADS_PER_ARENA_TURN" in dispatcher, "six-lane upload fairness must be retained"
assert "this.gpuUploadArenaCursor" in dispatcher, "rotating upload-lane start must be retained"
assert "WorkerResultInstallPolicy" in dispatcher, "bounded priority result installation policy missing"
assert "DEFAULT_MAX_PRIORITY_BURST" in dispatcher, "bounded urgent install burst missing"
assert "workerResultInstallPolicy.reset()" in dispatcher, "install policy reset on dispose missing"
assert "workerResultQueue" not in dispatcher, "legacy scanning result deque must be removed"
assert "workerResultInstallPolicy.pollError()" in dispatcher, "over-budget error path must use O(1) error lane"
assert "Iterator<SectionRenderDispatcher.WorkerResult>" not in dispatcher, "worker result queue must not be linearly scanned"
assert "PackedLightNibbles.write(blockLight, skyLight, cell, bl, sl)" in snapshot_builder, "snapshot light writes must use overwrite-aware nibble packer"
assert "Arrays.fill(this.blockLight" not in snapshot_builder, "redundant block-light scratch clear remains"
assert "Arrays.fill(this.skyLight" not in snapshot_builder, "redundant sky-light scratch clear remains"
assert "Arrays.fill(this.biomeQuartIds" not in snapshot_builder, "constant-zero biome IDs should not be cleared each snapshot"
assert not re.search(r"\b(?:this\.)?biomeQuartIds\s*\[[^\]]+\]\s*(?:=|\+=|\|=|&=)", snapshot_builder), "biome ID scratch must remain immutable zeroes"
assert "Arrays.fill(this.sparseTints" not in snapshot_builder, "sparse tint references should not be cleared twice"
assert "snapshot.sparseTintValues = null;" in snapshot_builder, "release must drop the snapshot alias before pooling scratch"
assert "snapshot.sparseTintValueCounts = null;" in snapshot_builder, "release must drop the active-count alias before pooling scratch"
assert "sparseTintValueCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT]" in snapshot_builder, "scratch must retain active counts for sparse tint capacity rows"
assert "SparseTintRowBuffer.ensureCapacity(reusableRow, count)" in snapshot_builder, "sparse tint rows must reuse capacity"
assert "Arrays.fill(scratch.sparseTints, null)" not in snapshot_builder, "sparse tint capacity must remain pooled"
assert "int[] sparseTintValueCounts;" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshot.java").read_text(), "snapshot active-count field is missing"
assert "sparseTints[r] = captureTintValues" in snapshot_builder, "every sparse tint row must be overwritten during build"
assert "sparseTintValueCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT]" in snapshot_builder
assert "countOut[countIndex] = count;" in snapshot_builder, "active tint prefix length must be recorded on each build"
assert "final int[] reusableRow, final int[] countOut, final int countIndex" in snapshot_builder, "sparse tint capture must accept its reusable row"
assert "SparseTintRowBuffer.ensureCapacity(reusableRow, count)" in snapshot_builder, "sparse tint row capacity must only grow when needed"
assert "activeCount != tintCounts[r]" in result_codec and "length < activeCount" in result_codec, "codec must serialize only the active sparse tint prefix"
assert "sparseTintValueCounts.length != SectionSnapshot.TINT_RESOLVER_COUNT" in result_codec, "codec must validate active-count array shape"
assert "private int[] blockStateIndices;" in worker_region, "worker region must cache the block-state index array"
assert "private byte[] blockLightNibbles;" in worker_region, "worker region must cache block-light bytes"
assert "private byte[] skyLightNibbles;" in worker_region, "worker region must cache sky-light bytes"
assert "this.blockStateIndices = snap.blockStateIndices;" in worker_region, "snapshot arrays must bind during load"
assert "this.blockLightNibbles = snap.blockLightNibbles;" in worker_region, "block-light view must bind during load"
assert "this.skyLightNibbles = snap.skyLightNibbles;" in worker_region, "sky-light view must bind during load"
assert "this.blockStateIndices = null;" in worker_region, "clear must release cached block-state indices"
assert "this.blockLightNibbles = null;" in worker_region, "clear must release cached block-light bytes"
assert "this.skyLightNibbles = null;" in worker_region, "clear must release cached sky-light bytes"
assert "private int[][] tintValues;" in worker_region, "worker region must cache the tint table"
assert "this.tintValues = snap.tints;" in worker_region, "tint table must bind during load"
assert "this.tintValues = null;" in worker_region, "clear must release cached tint rows"
assert "this.snap.tints" not in worker_region, "getBlockTint still dereferences snap for tint reads"
assert "return this.tintValues[row][cell];" in worker_region
encode_start = result_codec.index("public static byte[] encode(final SectionCompiler.Results results)")
encode_end = result_codec.index("\n\tprivate static final PrimitiveTopology[]", encode_start)
result_encode = result_codec[encode_start:encode_end]
assert "MeshData[] meshes" not in result_encode, "result encoder still allocates a mesh-reference array"
assert "ByteBuffer[] vertexBuffers" not in result_encode, "result encoder still allocates a vertex-buffer array"
assert "mesh.vertexBufferSlice().size()" in result_encode, "result size pass must use allocation-free buffer-slice size"
assert "mesh.vertexBuffer()" in result_encode, "result write pass must create the vertex view only when writing"
assert "results.renderedLayers.get(LAYERS[i])" in result_encode, "result encoder must retrieve meshes from its fixed layer map"
assert "return this.tintValues[row][cell];" in worker_region, "getBlockTint must use the cached tint table"
assert "this.snap.blockStateIndices" not in worker_region, "hot state lookup still dereferences snapshot arrays"
assert "this.snap.skyLightNibbles" not in worker_region, "hot sky-light lookup still dereferences snapshot arrays"
assert "this.snap.blockLightNibbles" not in worker_region, "hot block-light lookup still dereferences snapshot arrays"
assert "BlockState lastTintState = null;" in snapshot_builder, "snapshot builder must initialize its tint-state identity cache"
assert "if (state != lastTintState)" in snapshot_builder, "tint source cache must key by block-state identity"
assert "lastTintSources = blockColors.getTintSources(state);" in snapshot_builder, "tint source lookup must happen only on identity cache misses"
assert "List<BlockTintSource> sources = lastTintSources;" in snapshot_builder, "snapshot scan must use cached tint-source list"
assert "List<BlockTintSource> sources = blockColors.getTintSources(state);" not in snapshot_builder, "per-cell tint-source map lookup remains in the scan"
assert "public final class PackedLightNibbles" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/PackedLightNibbles.java").read_text(), "packed-light helper was not overlaid"
assert "stagedAllocationOrder" in uber, "per-arena staged-upload round-robin queue missing"
assert "enqueueStagedAllocation(key)" in uber, "deferred staged meshes must rotate to the queue tail"
assert "entriesVisitedThisTurn" in uber, "staged-upload work must be bounded per turn"
assert "budget.remainingBytes() < copyAlignment" in uber, "exhausted upload budget must stop scanning without rotating unserved keys"
assert "budget.remainingAllocations() <= 0" in uber, "copy-count exhaustion must stop queue churn"
assert "stagedAllocationDeferredOrder" in uber, "no-copy cleanup must continue after upload budget exhaustion"
assert "this.stagedAllocationDeferredOrder.removeLast()" in uber, "deferred keys must be restored in stable FIFO order"
assert "catch (RuntimeException | Error failure)" in uber, "failed uploads must requeue their live staged records"
assert "simulated staging-copy failure" in (root / "tools/v37-gpu-upload-budget-tests/stubs/com/mojang/blaze3d/vertex/StagingBuffer.java").read_text(), "upload exception recovery regression is missing"
assert "cancelled entry behind blocked uploads is reclaimed without GPU budget" in (root / "tools/v37-gpu-upload-budget-tests/ProgressiveUploadTest.java").read_text(), "budget-free cancellation regression is missing"
print("V38 progressive upload, V38-B result fairness, and V38-C upload round-robin source guards PASS")
'''
write(guards_rel, guards)

print("V38 progressive GPU uploads, bounded worker-result fairness, and per-arena upload round-robin applied.")
print("V38 packed-light nibble overwrite path applied; redundant scratch clears removed.")
print("V38 snapshot scratch reset elimination applied; biome IDs remain zero and sparse tint rows are fully overwritten.")
print("V38-H consecutive block-state tint-source cache applied.")
print("V38-I worker region snapshot array views cached on load and released on clear.")
print("V38-J worker region tint table cached on load and released on clear.")
print("V38-K mesh result encoder reuses the layer map and removes temporary reference arrays.")
print("V38-L sparse tint row buffers retain capacity in the bounded scratch pool.")
