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

# V38-K: avoid one MutableLong + IntConsumer lambda per translucent quad-sort result.
engine_source_dir = Path(__file__).resolve().parent / "engine"
mesh_index_writer_rel = "game/src/main/java/com/mojang/blaze3d/vertex/MeshSortIndexWriter.java"
mesh_index_writer_source = (engine_source_dir / "MeshSortIndexWriter.java").read_text()
write(mesh_index_writer_rel, mesh_index_writer_source)

mesh_data_rel = "game/src/main/java/com/mojang/blaze3d/vertex/MeshData.java"
mesh_data = read(mesh_data_rel)
mesh_data = replace_once(
    mesh_data,
    """         writeIndices(startIndices, this.indexWriter(pointer, this.indexType));
         return target.build();""",
    """         MeshSortIndexWriter.writeToNative(pointer, startIndices, this.indexType == IndexType.INT);
         return target.build();""",
    "write native quad indices with primitive cursor loops",
)
mesh_data = replace_once(
    mesh_data,
    """         IntConsumer output = switch (this.indexType) {
            case SHORT -> value -> target.putShort((short)value);
            case INT -> target::putInt;
         };
         writeIndices(sorting.sort(this.centroids), output);""",
    """         MeshSortIndexWriter.writeToBuffer(target, sorting.sort(this.centroids),
               this.indexType == IndexType.INT);""",
    "write ByteBuffer quad indices with primitive loops",
)
mesh_data = replace_once(
    mesh_data,
    """      private static void writeIndices(final int[] startIndices, final IntConsumer output) {
         for (int startIndex : startIndices) {
            output.accept(startIndex * 4 + 0);
            output.accept(startIndex * 4 + 1);
            output.accept(startIndex * 4 + 2);
            output.accept(startIndex * 4 + 2);
            output.accept(startIndex * 4 + 3);
            output.accept(startIndex * 4 + 0);
         }
      }

      private IntConsumer indexWriter(final long pointer, final IndexType indexType) {
         MutableLong nextIndex = new MutableLong(pointer);

         return switch (indexType) {
            case SHORT -> value -> MemoryUtil.memPutShort(nextIndex.getAndAdd(2L), (short)value);
            case INT -> value -> MemoryUtil.memPutInt(nextIndex.getAndAdd(4L), value);
         };
      }""",
    "",
    "remove per-sort IntConsumer and MutableLong index writer",
)
mesh_data = mesh_data.replace("import it.unimi.dsi.fastutil.ints.IntConsumer;\n", "")
mesh_data = mesh_data.replace("import org.apache.commons.lang3.mutable.MutableLong;\n", "")
write(mesh_data_rel, mesh_data)

# V38-P: fold three negative-coordinate comparisons into a single sign-bit check.
# Any negative X/Y/Z makes the bitwise OR negative; upper bounds remain explicit.
worker_region_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/WorkerRenderSectionRegion.java"
worker_region = read(worker_region_rel)

# V38-T: cache resolver identity -> tint row in the reusable worker region. This
# avoids the four-way identity chain on consecutive calls for the same resolver.
tint_resolver_cache_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintResolverRowCache.java"
tint_resolver_cache_source = (engine_source_dir / "TintResolverRowCache.java").read_text()
write(tint_resolver_cache_rel, tint_resolver_cache_source)

worker_region = replace_once(
    worker_region,
    """\tprivate int volOriginZ;""",
    """\tprivate int volOriginZ;
\tprivate TintMaskValueRow[] tintValueRows;
\tprivate static final ColorResolver[] TINT_RESOLVERS = new ColorResolver[] {
\t\t\tBiomeColors.GRASS_COLOR_RESOLVER,
\t\t\tBiomeColors.FOLIAGE_COLOR_RESOLVER,
\t\t\tBiomeColors.DRY_FOLIAGE_COLOR_RESOLVER,
\t\t\tBiomeColors.WATER_COLOR_RESOLVER
\t};
\tprivate final TintResolverRowCache tintResolverRowCache = new TintResolverRowCache();""",
    "add resolver order and reusable identity cache",
)
worker_region = replace_once(
    worker_region,
    """\t\tthis.snap = snap;
\t\tint[] palette = snap.blockStatePalette;""",
    """\t\tthis.snap = snap;
\t\tthis.tintValueRows = snap.tintValueRows;
\t\tthis.tintResolverRowCache.reset();
\t\tint[] palette = snap.blockStatePalette;""",
    "reset resolver cache when loading next worker snapshot",
)
worker_region = replace_once(
    worker_region,
    "int[] palette = snap.blockStatePalette;",
    "int[] palette = snap.blockStatePalette;\n\t\tint paletteCount = snap.blockStatePaletteCount;\n\t\tif (paletteCount < 0 || paletteCount > palette.length) {\n\t\t\tthrow new IllegalArgumentException(\"blockStatePaletteCount is outside the palette backing array\");\n\t\t}",
    "validate active palette prefix when loading worker snapshot",
)
worker_region = replace_once(
    worker_region,
    "if (this.paletteStates.length < palette.length)",
    "if (this.paletteStates.length < paletteCount)",
    "size worker palette storage from active palette count",
)
worker_region = replace_once(
    worker_region,
    "Arrays.copyOf(this.paletteStates, palette.length)",
    "Arrays.copyOf(this.paletteStates, paletteCount)",
    "grow worker palette storage only to active count",
)
worker_region = replace_once(
    worker_region,
    "this.activePaletteLength = palette.length;",
    "this.activePaletteLength = paletteCount;",
    "track exact active worker palette length",
)
worker_region = replace_once(
    worker_region,
    "for (int i = 0; i < palette.length; ++i)",
    "for (int i = 0; i < paletteCount; ++i)",
    "load only active worker palette IDs",
)
worker_region = replace_once(
    worker_region,
    """\t\tthis.snap = null;
\t\tthis.cardinal = null;""",
    """\t\tthis.snap = null;
\t\tthis.cardinal = null;
\t\tthis.tintValueRows = null;
\t\tthis.tintResolverRowCache.reset();""",
    "release cached resolver reference when clearing worker region",
)
worker_region = replace_once(
    worker_region,
    "int row = resolverRow(resolver);",
    "int row = this.tintResolverRowCache.lookup(resolver, TINT_RESOLVERS, this.tintValueRows);",
    "use cached resolver row in worker tint lookup",
)
worker_region = replace_once(
    worker_region,
    """\tprivate static int resolverRow(final ColorResolver resolver) {
\t\tif (resolver == BiomeColors.GRASS_COLOR_RESOLVER) {
\t\t\treturn SectionSnapshot.TINT_GRASS;
\t\t}
\t\tif (resolver == BiomeColors.FOLIAGE_COLOR_RESOLVER) {
\t\t\treturn SectionSnapshot.TINT_FOLIAGE;
\t\t}
\t\tif (resolver == BiomeColors.DRY_FOLIAGE_COLOR_RESOLVER) {
\t\t\treturn SectionSnapshot.TINT_DRY_FOLIAGE;
\t\t}
\t\tif (resolver == BiomeColors.WATER_COLOR_RESOLVER) {
\t\t\treturn SectionSnapshot.TINT_WATER;
\t\t}
\t\treturn -1;
\t}""",
    "",
    "remove repeated resolver identity comparison chain",
)
worker_region = replace_once(
    worker_region,
    "return this.snap.tints[row][cell];",
    "return this.tintResolverRowCache.lastValues.get(cell);",
    "use rank-indexed tint row view for sparse cells and direct index for dense cells",
)
write(worker_region_rel, worker_region)

# Compile/run resolver row identity, unknown resolver, and lifecycle reset checks.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_tint_resolver_row_cache.py")],
    check=True,
)

worker_region = replace_once(
    worker_region,
    """if (x < 0 || y < 0 || z < 0 || x >= SectionSnapshot.VOLUME_DIM || y >= SectionSnapshot.VOLUME_DIM
				|| z >= SectionSnapshot.VOLUME_DIM) {""",
    """if ((x | y | z) < 0 || x >= SectionSnapshot.VOLUME_DIM || y >= SectionSnapshot.VOLUME_DIM
				|| z >= SectionSnapshot.VOLUME_DIM) {""",
    "combine worker volume coordinate negative checks",
)
worker_region = replace_once(
    worker_region,
    """if (rx < 0 || ry < 0 || rz < 0 || rx >= SectionSnapshot.TINT_DIM || ry >= SectionSnapshot.TINT_DIM
				|| rz >= SectionSnapshot.TINT_DIM) {""",
    """if ((rx | ry | rz) < 0 || rx >= SectionSnapshot.TINT_DIM || ry >= SectionSnapshot.TINT_DIM
				|| rz >= SectionSnapshot.TINT_DIM) {""",
    "combine worker tint coordinate negative checks",
)
write(worker_region_rel, worker_region)

# Compile/run the exhaustive equivalence regression for the combined predicate.
volume_bounds_test_rel = "tools/v37-gpu-upload-budget-tests/VolumeCellBoundsTest.java"
volume_bounds_test = (engine_source_dir / "VolumeCellBoundsTest.java").read_text()
write(volume_bounds_test_rel, volume_bounds_test)
with tempfile.TemporaryDirectory(prefix="volume-cell-bounds-") as temp_dir:
    volume_bounds_test_path = ROOT / volume_bounds_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(volume_bounds_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "net.lax1dude.eaglercraft.v1_8.mesh.VolumeCellBoundsTest"],
        check=True,
    )

# V38-M: size worker result payloads from Result metadata, then create each vertex
# ByteBuffer view only once in the write pass. Avoid two tiny arrays per result.
mesh_result_codec_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshResultCodec.java"
mesh_result_codec = read(mesh_result_codec_rel)
mesh_result_codec = replace_once(
    mesh_result_codec,
    """\t\tMeshData[] meshes = new MeshData[LAYERS.length];
\t\tByteBuffer[] vertexBuffers = new ByteBuffer[LAYERS.length];
""",
    "",
    "remove temporary mesh and vertex view arrays from result encoding",
)
mesh_result_codec = replace_once(
    mesh_result_codec,
    """\t\t\tmeshes[i] = mesh;
\t\t\tif (mesh != null) {
\t\t\t\tlayerMask |= (1 << i);
\t\t\t\tByteBuffer vertex = mesh.vertexBuffer();
\t\t\t\tvertexBuffers[i] = vertex;
\t\t\t\t// The receiver regenerates translucent indices from vertex positions using its
\t\t\t\t// current camera sorting. Sending the worker's stale sorted indices is dead payload.
\t\t\t\ttotalBytes += 18 + vertex.remaining();
\t\t\t}""",
    """\t\t\tif (mesh != null) {
\t\t\t\tlayerMask |= (1 << i);
\t\t\t\t// The receiver regenerates translucent indices from vertex positions using its
\t\t\t\t// current camera sorting. Sending the worker's stale sorted indices is dead payload.
\t\t\t\ttotalBytes += 18 + mesh.vertexBufferSlice().size();
\t\t\t}""",
    "size vertex payloads without constructing ByteBuffer views",
)
mesh_result_codec = replace_once(
    mesh_result_codec,
    "\t\t\tMeshData mesh = meshes[i];",
    "\t\t\tMeshData mesh = results.renderedLayers.get(LAYERS[i]);",
    "read layer mesh directly during serialization",
)
mesh_result_codec = replace_once(
    mesh_result_codec,
    "pos = putBuffer(out, pos, vertexBuffers[i]);",
    "pos = putBuffer(out, pos, mesh.vertexBuffer());",
    "create one vertex view only when writing result bytes",
)
write(mesh_result_codec_rel, mesh_result_codec)

# V38-O: the codec has exactly four tint resolver rows; hold their bit counts in
# primitive locals rather than allocating a four-element int[] for every worker job.
mesh_job_codec_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshJobCodec.java"
mesh_job_codec = read(mesh_job_codec_rel)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "\t\tint p = s.blockStatePalette.length;",
    "\t\tint p = s.blockStatePaletteCount;\n\t\tif (p < 0 || p > s.blockStatePalette.length || p > SectionSnapshot.VOLUME_CELLS) {\n\t\t\tthrow new IllegalArgumentException(\"blockStatePaletteCount is outside the palette backing array\");\n\t\t}",
    "size worker palette serialization from the active prefix",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "s.blockStatePalette = palette;",
    "s.blockStatePalette = palette;\n\t\ts.blockStatePaletteCount = p;",
    "record exact palette count on worker decode",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\tif (sparseTints) {
\t\t\tif (s.sparseTintValues.length != SectionSnapshot.TINT_RESOLVER_COUNT) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValues must be " + SectionSnapshot.TINT_RESOLVER_COUNT + " rows");
\t\t\t}
\t\t} else if (s.tints == null || s.tints.length != SectionSnapshot.TINT_RESOLVER_COUNT) {""",
    """\t\tif (sparseTints) {
\t\t\tif (s.sparseTintValues.length != SectionSnapshot.TINT_RESOLVER_COUNT) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValues must be " + SectionSnapshot.TINT_RESOLVER_COUNT + " rows");
\t\t\t}
\t\t\tif (s.sparseTintValueCounts != null
\t\t\t\t\t&& s.sparseTintValueCounts.length != SectionSnapshot.TINT_RESOLVER_COUNT) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValueCounts must be " + SectionSnapshot.TINT_RESOLVER_COUNT + " rows");
\t\t\t}
\t\t} else if (s.tints == null || s.tints.length != SectionSnapshot.TINT_RESOLVER_COUNT) {""",
    "validate sparse tint active-count array dimensions",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "\t\tint[] tintCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT];",
    "\t\tint tintCount0 = 0;\n\t\tint tintCount1 = 0;\n\t\tint tintCount2 = 0;\n\t\tint tintCount3 = 0;",
    "replace per-job tint count array with four scalar counters",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\tfor (int r = 0; r < SectionSnapshot.TINT_RESOLVER_COUNT; ++r) {
\t\t\tif (!sparseTints && (s.tints[r] == null || s.tints[r].length != SectionSnapshot.TINT_CELLS)) {""",
    """\t\tfor (int r = 0; r < SectionSnapshot.TINT_RESOLVER_COUNT; ++r) {
\t\t\tint tintCount = 0;
\t\t\tif (!sparseTints && (s.tints[r] == null || s.tints[r].length != SectionSnapshot.TINT_CELLS)) {""",
    "count each tint row into a scalar",
)
count_loop_pattern = re.compile(
    r"(?m)^(?P<indent>\t*)for \(int i = 0; i < (?P<bound>[^;\n]+); \+\+i\) \{\n"
    r"(?P=indent)\t+(?:tintCount|tintCounts\[r\]) \+= Integer\.bitCount\(s\.tintMask\[r\]\[i\] & 0xFF\);\n"
    r"(?P=indent)\}$"
)
count_loop_matches = list(count_loop_pattern.finditer(mesh_job_codec))
if len(count_loop_matches) != 1:
    nearby = [line for line in mesh_job_codec.splitlines() if "Integer.bitCount(s.tintMask[r][i]" in line]
    raise SystemExit(f"sparse tint count loop: expected one bit-count loop, found {len(count_loop_matches)}; candidates={nearby}")
count_loop_match = count_loop_matches[0]
count_indent = count_loop_match.group("indent")
count_inner = count_indent + "\t"
count_deep = count_inner + "\t"
count_loop_bound = count_loop_match.group("bound")
count_loop_replacement = (
    count_indent + "if (sparseTints) {\n"
    + count_inner + "int[] sparseRow = s.sparseTintValues[r];\n"
    + count_inner + "if (sparseRow == null || sparseRow.length > SectionSnapshot.TINT_CELLS) {\n"
    + count_deep + 'throw new IllegalArgumentException("sparseTintValues[" + r + "] has an invalid length");\n'
    + count_inner + "}\n"
    + count_inner + "int activeCount = s.sparseTintValueCounts == null ? sparseRow.length : s.sparseTintValueCounts[r];\n"
    + count_inner + "if (activeCount < 0 || activeCount > sparseRow.length || activeCount > SectionSnapshot.TINT_CELLS) {\n"
    + count_deep + 'throw new IllegalArgumentException("sparseTintValues[" + r + "] has an invalid active count");\n'
    + count_inner + "}\n"
    + count_inner + "tintCount = activeCount;\n"
    + count_indent + "} else {\n"
    + count_inner + f"for (int i = 0; i < {count_loop_bound}; ++i) {{\n"
    + count_deep + "tintCount += Integer.bitCount(s.tintMask[r][i] & 0xFF);\n"
    + count_inner + "}\n"
    + count_indent + "}"
)
mesh_job_codec = (
    mesh_job_codec[:count_loop_match.start()]
    + count_loop_replacement
    + mesh_job_codec[count_loop_match.end():]
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\t\tif (sparseTints && (s.sparseTintValues[r] == null || s.sparseTintValues[r].length != tintCounts[r])) {
\t\t\t\tthrow new IllegalArgumentException("sparseTintValues[" + r + "] must be " + tintCounts[r] + " values");
\t\t\t}""",
    """\t\t\tif (r == 0) {
\t\t\t\ttintCount0 = tintCount;
\t\t\t} else if (r == 1) {
\t\t\t\ttintCount1 = tintCount;
\t\t\t} else if (r == 2) {
\t\t\t\ttintCount2 = tintCount;
\t\t\t} else if (r == 3) {
\t\t\t\ttintCount3 = tintCount;
\t\t\t} else {
\t\t\t\tthrow new IllegalStateException("unsupported tint resolver count " + SectionSnapshot.TINT_RESOLVER_COUNT);
\t\t\t}""",
    "store fixed tint row counts after validating sparse row storage",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\tfor (int r = 0; r < SectionSnapshot.TINT_RESOLVER_COUNT; ++r) {
\t\t\ttotal += tintCounts[r] << 2;
\t\t}""",
    """\t\ttotal += (tintCount0 + tintCount1 + tintCount2 + tintCount3) << 2;""",
    "sum scalar tint value counts for exact output allocation",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "\t\t\tbuf.putShort((short) tintCounts[r]);",
    "\t\t\tint rowTintCount = r == 0 ? tintCount0 : r == 1 ? tintCount1 : r == 2 ? tintCount2 : tintCount3;\n\t\t\tbuf.putShort((short) rowTintCount);",
    "write scalar tint count into row header",
)
if "tintCounts[" in mesh_job_codec:
    raise SystemExit("legacy tintCounts array reference remains after scalar conversion")
write(mesh_job_codec_rel, mesh_job_codec)

# V38-R: tint masks are already LSB-first bitsets. Emit only their set cells,
# instead of scanning all 5,832 possible cells for every resolver row.
tint_mask_writer_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueWriter.java"
tint_mask_writer_source = (engine_source_dir / "TintMaskValueWriter.java").read_text()
write(tint_mask_writer_rel, tint_mask_writer_source)

tint_mask_reader_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueReader.java"
tint_mask_reader_source = (engine_source_dir / "TintMaskValueReader.java").read_text()
write(tint_mask_reader_rel, tint_mask_reader_source)

tint_mask_value_row_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueRow.java"
tint_mask_value_row_source = (engine_source_dir / "TintMaskValueRow.java").read_text()
write(tint_mask_value_row_rel, tint_mask_value_row_source)

mesh_job_codec = read(mesh_job_codec_rel)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\t\tint next = 0;
\t\t\tfor (int i = 0; i < SectionSnapshot.TINT_CELLS; ++i) {
\t\t\t\tif ((mask[i >> 3] & (1 << (i & 7))) != 0) {
\t\t\t\t\tbuf.putInt(sparseTints ? row[next++] : row[i]);
\t\t\t\t}
\t\t\t}""",
    """\t\t\tTintMaskValueWriter.writePresentValues(buf, mask, row, sparseTints ? rowTintCount : row.length, sparseTints, SectionSnapshot.TINT_CELLS);""",
    "serialize only tint-mask set bits in ascending order",
)
write(mesh_job_codec_rel, mesh_job_codec)

# V38-U: sparse rows use a bulk sentinel fill plus set-bit reads; dense rows retain
# a single pass to avoid filling and then overwriting most of the row.
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\t\tint[] row = new int[SectionSnapshot.TINT_CELLS];
\t\t\tfor (int i = 0; i < SectionSnapshot.TINT_CELLS; ++i) {
\t\t\t\trow[i] = (mask[i >> 3] & (1 << (i & 7))) != 0 ? buf.getInt() : -1;
\t\t\t}""",
    """\t\t\tTintMaskValueRow row = TintMaskValueRow.readPresentValues(buf, mask, valueCount, SectionSnapshot.TINT_CELLS);""",
    "decode sparse rows into compact worker tint row views",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "int[][] tints = new int[SectionSnapshot.TINT_RESOLVER_COUNT][];",
    "TintMaskValueRow[] tintValueRows = new TintMaskValueRow[SectionSnapshot.TINT_RESOLVER_COUNT];",
    "replace worker tint dense row matrix with row view array",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "tints[r] = row;",
    "tintValueRows[r] = row;",
    "store decoded compact tint row view",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    "s.tintMask = tintMask;\n\t\ts.tints = tints;",
    "s.tintMask = tintMask;\n\t\ts.tintValueRows = tintValueRows;\n\t\ts.tints = null;",
    "retain row views and drop dense tint matrix",
)
mesh_job_codec = replace_once(
    mesh_job_codec,
    """\t\t\tint actualCount = 0;
\t\t\tfor (int i = 0; i < mask.length; ++i) {
\t\t\t\tactualCount += Integer.bitCount(mask[i] & 0xFF);
\t\t\t}
\t\t\tif (valueCount != actualCount) {
\t\t\t\tthrow new IllegalStateException("bad tint value count " + valueCount + ", mask has " + actualCount);
\t\t\t}""",
    "",
    "fuse tint mask count validation into decode traversal",
)
write(mesh_job_codec_rel, mesh_job_codec)

# Compile/run compact sparse worker tint-row decoding and dense lookup equivalence.
tint_mask_value_row_test_rel = "tools/v37-gpu-upload-budget-tests/TintMaskValueRowTest.java"
tint_mask_value_row_test = (engine_source_dir / "TintMaskValueRowTest.java").read_text()
write(tint_mask_value_row_test_rel, tint_mask_value_row_test)
with tempfile.TemporaryDirectory(prefix="tint-mask-value-row-") as temp_dir:
    tint_mask_value_reader_path = ROOT / tint_mask_reader_rel
    tint_mask_value_row_path = ROOT / tint_mask_value_row_rel
    tint_mask_value_row_test_path = ROOT / tint_mask_value_row_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(tint_mask_value_reader_path), str(tint_mask_value_row_path),
         str(tint_mask_value_row_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.TintMaskValueRowTest"],
        check=True,
    )
print("V38-AT compact sparse worker tint rows preserve exact dense lookup semantics.")

# Compile/run sparse/dense decode equivalence, partial-tail, and fused count-validation tests.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_tint_mask_value_reader.py")],
    check=True,
)

# Compile/run sparse and dense serialization equivalence tests.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_tint_mask_value_writer.py")],
    check=True,
)

# Compile/run exact short/int index sequence tests for both native and ByteBuffer writers.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_mesh_sort_index_writer.py")],
    check=True,
)

# Bound each render-layer lane's turn so a solid-layer backlog cannot monopolize
# the shared per-frame copy allowance before cutout/translucent lanes are visited.
dispatcher_rel = "game/src/main/java/net/minecraft/client/renderer/chunk/SectionRenderDispatcher.java"
dispatcher = read(dispatcher_rel)

mesh_worker_runtime_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshWorkerRuntime.java"
mesh_worker_runtime = read(mesh_worker_runtime_rel)
mesh_worker_runtime = replace_once(
    mesh_worker_runtime,
    "public static boolean ensureTableCoverage(final int[] paletteIds) {",
    """public static boolean ensureTableCoverage(final int[] paletteIds) {
		return ensureTableCoverage(paletteIds, paletteIds.length);
	}

	public static boolean ensureTableCoverage(final int[] paletteIds, final int paletteCount) {
		if (paletteCount < 0 || paletteCount > paletteIds.length) {
			throw new IllegalArgumentException("paletteCount is outside the palette backing array");
		}""",
    "add active-prefix model table coverage overload",
)
mesh_worker_runtime = replace_once(
    mesh_worker_runtime,
    "for (int id : paletteIds) {",
    "for (int i = 0; i < paletteCount; ++i) {\n\t\t\tint id = paletteIds[i];",
    "scan only active model table palette IDs",
)
write(mesh_worker_runtime_rel, mesh_worker_runtime)

# V38-X: Enum.values() returns a new array on each call. Both of these dispatcher
# loops run repeatedly (per frame / per section upload callback), so share one
# immutable-by-convention enum-order array for the lifetime of the dispatcher class.
dispatcher = replace_once(
    dispatcher,
    "public class SectionRenderDispatcher {",
    """public class SectionRenderDispatcher {
   private static final ChunkSectionLayer[] CHUNK_SECTION_LAYERS = ChunkSectionLayer.values();""",
    "cache chunk section layer enum values once",
)
dispatcher = replace_once(
    dispatcher,
    """for (Entry<ChunkSectionLayer, MeshData> entry : results.renderedLayers.entrySet()) {
                  MeshData meshData = entry.getValue();""",
    """for (ChunkSectionLayer layer : results.renderedLayers.keySet()) {
                  MeshData meshData = results.renderedLayers.get(layer);""",
    "iterate rendered layer keys without allocating entry wrappers",
)
dispatcher = replace_once(
    dispatcher,
    "entry.getKey(), compiledSectionMesh, meshData.vertexBuffer(), meshData.indexBuffer()",
    "layer, compiledSectionMesh, meshData.vertexBuffer(), meshData.indexBuffer()",
    "use rendered layer key directly in mesh install",
)
dispatcher = dispatcher.replace("import java.util.Map.Entry;" + chr(10), "")

dispatcher = replace_once(
    dispatcher,
    "ChunkSectionLayer[] layers = ChunkSectionLayer.values();",
    "ChunkSectionLayer[] layers = CHUNK_SECTION_LAYERS;",
    "reuse cached section layer array in per-frame upload loop",
)
dispatcher = replace_once(
    dispatcher,
    "for (ChunkSectionLayer layer : ChunkSectionLayer.values()) {",
    "for (ChunkSectionLayer layer : CHUNK_SECTION_LAYERS) {",
    "reuse cached section layer array in mesh completion check",
)

# Avoid allocating/serializing a full worker blob when model-table coverage is
# unavailable and the exact same section will fall back to the inline compiler.
dispatcher = replace_once(
    dispatcher,
    """               blockEntityPositions = snapshot.blockEntityPositions;
               jobBytes = MeshJobCodec.encode(snapshot);
               tableCovered = MeshWorkerRuntime.ensureTableCoverage(snapshot.blockStatePalette);""",
    """               blockEntityPositions = snapshot.blockEntityPositions;
               tableCovered = MeshWorkerRuntime.ensureTableCoverage(snapshot.blockStatePalette, snapshot.blockStatePaletteCount);
               jobBytes = tableCovered ? MeshJobCodec.encode(snapshot) : null;""",
    "check model-table coverage before allocating a worker job blob",
)
dispatcher, fair_turn_changes = re.subn(
    r"(GPU_UPLOADS_PER_ARENA_TURN\s*=\s*)\d+",
    r"\g<1>2",
    dispatcher,
)
if fair_turn_changes != 1:
    raise SystemExit(f"expected one GPU_UPLOADS_PER_ARENA_TURN declaration, found {fair_turn_changes}")
write(dispatcher_rel, dispatcher)

# Verify keySet traversal preserves entrySet iteration order before using direct map lookups.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_map_keyset_iteration.py")],
    check=True,
)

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

# V38-V: job IDs are primitive ints. Avoid boxing them on in-flight map put/get/remove
# during worker dispatch, callback, result installation, cancellation, and telemetry.
dispatcher = replace_once(
    dispatcher,
    "private final Map<Integer, SectionRenderDispatcher.RenderSection.CompileTask> workerInFlight = new HashMap<>();",
    "private final Int2ObjectOpenHashMap<SectionRenderDispatcher.RenderSection.CompileTask> workerInFlight = new Int2ObjectOpenHashMap<>();",
    "replace boxed worker in-flight map with primitive int-keyed map",
)
dispatcher = dispatcher.replace("import java.util.HashMap;" + chr(10), "")
dispatcher = dispatcher.replace(
    "import java.util.Map;" + chr(10),
    "import java.util.Map;" + chr(10) + "import it.unimi.dsi.fastutil.ints.Int2ObjectOpenHashMap;" + chr(10),
)
write(dispatcher_rel, dispatcher)

# V38-AS: pool block-entity candidate arrays across the asynchronous worker lifetime.
dispatcher = replace_once(
    dispatcher,
    "import net.lax1dude.eaglercraft.v1_8.mesh.MeshJobCodec;",
    "import net.lax1dude.eaglercraft.v1_8.mesh.BlockEntityPositionBufferPool;\nimport net.lax1dude.eaglercraft.v1_8.mesh.MeshJobCodec;",
    "import bounded block-entity candidate buffer pool",
)
dispatcher = replace_once(
    dispatcher,
    "private long @Nullable [] workerBlockEntityPositions;",
    "private long @Nullable [] workerBlockEntityPositions;\n         private int workerBlockEntityPositionCount;",
    "track active block-entity candidate prefix on compile task",
)
dispatcher = replace_once(
    dispatcher,
    """            long[] blockEntityPositions;
            try {
               snapshot.jobId = jobId;
               blockEntityPositions = snapshot.blockEntityPositions;
               tableCovered = MeshWorkerRuntime.ensureTableCoverage(snapshot.blockStatePalette, snapshot.blockStatePaletteCount);
               jobBytes = tableCovered ? MeshJobCodec.encode(snapshot) : null;
            } finally {
               SectionSnapshotBuilder.release(snapshot);
            }
            net.lax1dude.eaglercraft.v1_8.minecraft.EaglerClientPerf.meshSnapshot(""",
    """            long[] blockEntityPositions = null;
            int blockEntityPositionCount = 0;
            boolean blockEntityPositionsTransferred = false;
            try {
               try {
                  snapshot.jobId = jobId;
                  blockEntityPositions = snapshot.blockEntityPositions;
                  blockEntityPositionCount = snapshot.blockEntityPositionCount;
                  tableCovered = MeshWorkerRuntime.ensureTableCoverage(snapshot.blockStatePalette, snapshot.blockStatePaletteCount);
                  jobBytes = tableCovered ? MeshJobCodec.encode(snapshot) : null;
               } finally {
                  SectionSnapshotBuilder.release(snapshot);
               }
               net.lax1dude.eaglercraft.v1_8.minecraft.EaglerClientPerf.meshSnapshot(""",
    "hold block-entity buffer lease through asynchronous worker routing",
)
dispatcher = replace_once(
    dispatcher,
    """            this.verifyJobBytes = verifyCopy; // exact worker inputs for the 1-in-32 tripwire
            this.workerBlockEntityPositions = blockEntityPositions;
            this.workerJobId = jobId;
            SectionRenderDispatcher.this.workerInFlight.put(jobId, this);
            return DISPATCH_ROUTED;
         }""",
    """            this.verifyJobBytes = verifyCopy; // exact worker inputs for the 1-in-32 tripwire
            this.workerBlockEntityPositions = blockEntityPositions;
            this.workerBlockEntityPositionCount = blockEntityPositionCount;
            this.workerJobId = jobId;
            SectionRenderDispatcher.this.workerInFlight.put(jobId, this);
            blockEntityPositionsTransferred = true;
            return DISPATCH_ROUTED;
            } finally {
               if (!blockEntityPositionsTransferred) {
                  this.workerBlockEntityPositions = null;
                  this.workerBlockEntityPositionCount = 0;
                  BlockEntityPositionBufferPool.release(blockEntityPositions);
               }
            }
         }""",
    "transfer or release block-entity position buffer lease exactly once",
)
dispatcher = replace_once(
    dispatcher,
    """         private List<BlockEntity> collectBlockEntities() {
            long[] candidates = this.workerBlockEntityPositions;
            this.workerBlockEntityPositions = null;
            if (candidates == null || candidates.length == 0) {
               return List.of();
            }
            List<BlockEntity> out = new ArrayList<>(candidates.length);
            BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
            for (long packedPos : candidates) {
               pos.set(BlockPos.getX(packedPos), BlockPos.getY(packedPos), BlockPos.getZ(packedPos));
               BlockEntity blockEntity = this.region.getBlockEntity(pos);
               if (blockEntity != null) {
                  out.add(blockEntity);
               }
            }
            return out;
         }

         void releaseWorkerBlockEntityPositions() {
            this.workerBlockEntityPositions = null;
         }""",
    """         private List<BlockEntity> collectBlockEntities() {
            long[] candidates = this.workerBlockEntityPositions;
            int candidateCount = this.workerBlockEntityPositionCount;
            if (candidates == null || candidateCount == 0) {
               this.releaseWorkerBlockEntityPositions();
               return List.of();
            }
            List<BlockEntity> out = new ArrayList<>(candidateCount);
            BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
            try {
               for (int i = 0; i < candidateCount; ++i) {
                  long packedPos = candidates[i];
                  pos.set(BlockPos.getX(packedPos), BlockPos.getY(packedPos), BlockPos.getZ(packedPos));
                  BlockEntity blockEntity = this.region.getBlockEntity(pos);
                  if (blockEntity != null) {
                     out.add(blockEntity);
                  }
               }
            } finally {
               this.releaseWorkerBlockEntityPositions();
            }
            return out;
         }

         void releaseWorkerBlockEntityPositions() {
            long[] candidates = this.workerBlockEntityPositions;
            this.workerBlockEntityPositions = null;
            this.workerBlockEntityPositionCount = 0;
            BlockEntityPositionBufferPool.release(candidates);
         }""",
    "consume active candidate positions and return the retained array",
)
dispatcher = replace_once(
    dispatcher,
    "            this.workerBlockEntityPositions = null;\n            RenderSection.this.onCompileTaskFinished(this);",
    "            this.releaseWorkerBlockEntityPositions();\n            RenderSection.this.onCompileTaskFinished(this);",
    "return worker candidate buffer when retained inputs are released",
)
dispatcher = replace_once(
    dispatcher,
    "               this.workerBlockEntityPositions = null;\n               int jobId = this.workerJobId;",
    "               this.releaseWorkerBlockEntityPositions();\n               int jobId = this.workerJobId;",
    "return worker candidate buffer on task cancellation",
)
write(dispatcher_rel, dispatcher)

# V38-E: packed-light scratch arrays are filled sequentially, so the even cell can
# overwrite each packed byte and the odd cell can set its high nibble without pre-clearing.
packed_light_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/PackedLightNibbles.java"
packed_light_source = (engine_source_dir / "PackedLightNibbles.java").read_text()
write(packed_light_rel, packed_light_source)

tint_metadata_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintSourceMetadataCache.java"
tint_metadata_source = (engine_source_dir / "TintSourceMetadataCache.java").read_text()
write(tint_metadata_rel, tint_metadata_source)

tint_cursor_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintCellCursor.java"
tint_cursor_source = (engine_source_dir / "TintCellCursor.java").read_text()
write(tint_cursor_rel, tint_cursor_source)

# V38-AQ: keep the sparse tint-row count separate from retained backing capacity.
section_snapshot_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshot.java"
section_snapshot = read(section_snapshot_rel)
section_snapshot = replace_once(
    section_snapshot,
    "public int[][] tints;",
    "public int[][] tints;\n\t/** Decoded worker tint rows; sparse masks retain compact values and rank metadata. */\n\tpublic TintMaskValueRow[] tintValueRows;",
    "add compact worker tint row views",
)
section_snapshot = replace_once(
    section_snapshot,
    "public int[][] sparseTintValues;",
    "public int[][] sparseTintValues;\n\t/** Active value count for each sparse tint row; backing rows may retain spare capacity. */\n\tpublic int[] sparseTintValueCounts;",
    "add active sparse tint row counts",
)
section_snapshot = replace_once(
    section_snapshot,
    "public int[] blockStatePalette;",
    "public int[] blockStatePalette;\n\t/** Number of valid IDs in the reusable palette backing array. */\n\tpublic int blockStatePaletteCount;",
    "add active block-state palette prefix length",
)
section_snapshot = replace_once(
    section_snapshot,
    "public long[] blockEntityPositions;",
    "public long[] blockEntityPositions;\n\t/** Valid prefix length for the pooled candidate-position buffer. */\n\tpublic int blockEntityPositionCount;",
    "add active block-entity position count",
)
write(section_snapshot_rel, section_snapshot)

sparse_tint_row_buffer_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SparseTintRowBuffer.java"
sparse_tint_row_buffer_source = (engine_source_dir / "SparseTintRowBuffer.java").read_text()
write(sparse_tint_row_buffer_rel, sparse_tint_row_buffer_source)

block_entity_buffer_pool_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/BlockEntityPositionBufferPool.java"
block_entity_buffer_pool_source = (engine_source_dir / "BlockEntityPositionBufferPool.java").read_text()
write(block_entity_buffer_pool_rel, block_entity_buffer_pool_source)

snapshot_builder_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshotBuilder.java"
snapshot_builder = read(snapshot_builder_rel)
# V38-L: the only production caller runs sectionHasFluid() before build(); workerable
# snapshots therefore contain no fluids, so do not re-query fluid state for every center cell.
snapshot_builder, fluid_water_checks_removed = re.subn(
    r"(?m)^([ \t]*)if \(state\.getFluidState\(\)\.getType\(\)\.isSame\(Fluids\.WATER\)\) \{\n[ \t]*markTintCell\(tintMask\[SectionSnapshot\.TINT_WATER\], cell\);\n\1\}",
    "",
    snapshot_builder,
    count=1,
)
if fluid_water_checks_removed != 1:
    raise SystemExit(f"expected one fluid-water tint check to remove, found {fluid_water_checks_removed}")
snapshot_builder = snapshot_builder.replace("import net.minecraft.world.level.material.Fluids;\n", "")
snapshot_builder = replace_once(
    snapshot_builder,
    "final int[][] sparseTints = new int[SectionSnapshot.TINT_RESOLVER_COUNT][];",
    "final int[][] sparseTints = new int[SectionSnapshot.TINT_RESOLVER_COUNT][];\n\t\tfinal TintSourceMetadataCache tintSourceMetadata = new TintSourceMetadataCache();",
    "add tint metadata cache to pooled scratch",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "final TintSourceMetadataCache tintSourceMetadata = new TintSourceMetadataCache();",
    """final TintSourceMetadataCache tintSourceMetadata = new TintSourceMetadataCache();
		final TintCellCursor tintCellCursor = new TintCellCursor();""",
    "add reusable tint-cell cursor to scratch",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "int id = Block.getId(state);",
    """if (state != lastPaletteState) {
				lastPaletteState = state;
				lastPaletteId = Block.getId(state);
				lastPaletteStateIsAir = state.isAir();
				lastCenterMetadataResolved = false;
				int paletteId = lastPaletteId;
				lastPaletteIndex = paletteMap.get(paletteId);
				if (lastPaletteIndex < 0) {
					lastPaletteIndex = paletteList.size();
					paletteMap.put(paletteId, lastPaletteIndex);
					paletteList.add(paletteId);
				}
			}
			int id = lastPaletteId;""",
    "reuse palette ID across contiguous identical block states",
)
# V38-AB: reuse the palette slot for each contiguous BlockState identity run.
snapshot_builder, palette_cache_changes = re.subn(
    r"(?m)^[ \t]*int pi = paletteMap\.get\(id\);\n[ \t]*if \(pi < 0\) \{\n[ \t]*pi = paletteList\.size\(\);\n[ \t]*paletteMap\.put\(id, pi\);\n[ \t]*paletteList\.add\(id\);\n[ \t]*\}\n[ \t]*indices\[cell\] = pi;",
    "indices[cell] = lastPaletteIndex;",
    snapshot_builder,
    count=1,
)
if palette_cache_changes != 1:
    raise SystemExit(f"expected one per-cell palette map lookup block to replace, found {palette_cache_changes}")

snapshot_builder = replace_once(
    snapshot_builder,
    "if (!state.isAir() && x > 0 && x < 17 && y > 0 && y < 17 && z > 0 && z < 17) {",
    "if (!lastPaletteStateIsAir && x > 0 && x < 17 && y > 0 && y < 17 && z > 0 && z < 17) {",
    "use cached air-state flag in center snapshot branch",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "int cell = 0;",
    """BlockState lastPaletteState = null;
		int lastPaletteId = 0;
		int lastPaletteIndex = -1;
		boolean lastPaletteStateIsAir = true;
		boolean lastCenterMetadataResolved = false;
		boolean lastCenterStateHasBlockEntity = false;
		List<BlockTintSource> lastCenterTintSources = java.util.Collections.emptyList();
		int cell = 0;""",
    "create one-entry tint-source identity cache",
)
# V38-AC: block-entity capability is immutable per BlockState identity.
# Resolve it lazily, and only when that identity is encountered in the center cube.
snapshot_builder = replace_once(
    snapshot_builder,
    "if (state.hasBlockEntity()) {",
    """if (!lastCenterMetadataResolved) {
							lastCenterMetadataResolved = true;
							lastCenterStateHasBlockEntity = state.hasBlockEntity();
							lastCenterTintSources = blockColors.getTintSources(state);
							scratch.tintSourceMetadata.update(lastCenterTintSources, state, TINT_RESOLVERS);
						}
						if (lastCenterStateHasBlockEntity) {""",
    "cache block-entity capability for center identity runs",
)

snapshot_builder = replace_once(
    snapshot_builder,
    "List<BlockTintSource> sources = blockColors.getTintSources(state);",
    """List<BlockTintSource> sources = lastCenterTintSources;""",
    "reuse tint-source list for consecutive identical block states",
)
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
snapshot_builder = replace_once(
    snapshot_builder,
    "int row = resolverRow(source.biomeColorResolver());",
    "int row = scratch.tintSourceMetadata.resolverRow(i);",
    "read cached tint resolver row",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "int tintY = y + source.biomeColorYOffset(state);",
    "int tintY = y + scratch.tintSourceMetadata.yOffset(i);",
    "read cached tint Y offset",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\tprivate static int resolverRow(final ColorResolver resolver) {
\t\tfor (int i = 0; i < TINT_RESOLVERS.length; ++i) {
\t\t\tif (resolver == TINT_RESOLVERS[i]) {
\t\t\t\treturn i;
\t\t\t}
\t\t}
\t\treturn -1;
\t}""",
    "",
    "remove obsolete builder-local resolver scan",
)
# V38-I: tint-mask bits are visited in ascending order. Reuse a monotonic
# coordinate cursor to avoid decoding every set bit with three divisions/modulos.
snapshot_builder = replace_once(
    snapshot_builder,
    "sparseTints[r] = captureTintValues(tintMask[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ);",
    "sparseTints[r] = captureTintValues(tintMask[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ, scratch.tintCellCursor);",
    "pass pooled tint cursor to sparse resolver capture",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "final int volOriginX, final int volOriginY, final int volOriginZ) {",
    "final int volOriginX, final int volOriginY, final int volOriginZ, final TintCellCursor cursor) {",
    "accept incremental cursor in sparse tint capture",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "int next = 0;",
    "int next = 0;\n\t\tcursor.reset();",
    "reset cursor for each resolver mask",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """int z = tc % SectionSnapshot.TINT_DIM;
\t\t\t\tint y = (tc / SectionSnapshot.TINT_DIM) % SectionSnapshot.TINT_DIM;
\t\t\t\tint x = tc / (SectionSnapshot.TINT_DIM * SectionSnapshot.TINT_DIM);""",
    """cursor.advanceTo(tc);
\t\t\t\tint x = cursor.x();
\t\t\t\tint y = cursor.y();
\t\t\t\tint z = cursor.z();""",
    "replace per-cell flat-index decode with incremental coordinate carries",
)
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_tint_cell_cursor.py")],
    check=True,
)

snapshot_builder, light_writer_changes = re.subn(
    r"if \(\(cell & 1\) == 0\) \{\s*blockLight\[nb\] \|= \(byte\) bl;\s*skyLight\[nb\] \|= \(byte\) sl;\s*\} else \{\s*blockLight\[nb\] \|= \(byte\) \(bl << 4\);\s*skyLight\[nb\] \|= \(byte\) \(sl << 4\);\s*\}",
    "PackedLightNibbles.write(blockLight, skyLight, cell, bl, sl);",
    snapshot_builder,
    count=1,
)
if light_writer_changes != 1:
    raise SystemExit(f"expected one packed-light writer to replace, found {light_writer_changes}")
# V38-N: hoist section world X/Y calculations out of the inner cell loop.
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {
\t\t\tfor (int y = 0; y < SectionSnapshot.VOLUME_DIM; ++y) {
\t\t\t\tfor (int z = 0; z < SectionSnapshot.VOLUME_DIM; ++z, ++cell) {
\t\t\t\t\tint blockX = volOriginX + x;
\t\t\t\t\tint blockY = volOriginY + y;
\t\t\t\t\tint blockZ = volOriginZ + z;""",
    """\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {
\t\t\tint blockX = volOriginX + x;
\t\t\tfor (int y = 0; y < SectionSnapshot.VOLUME_DIM; ++y) {
\t\t\t\tint blockY = volOriginY + y;
\t\t\t\tfor (int z = 0; z < SectionSnapshot.VOLUME_DIM; ++z, ++cell) {
\t\t\t\t\tint blockZ = volOriginZ + z;""",
    "hoist world X and Y coordinates to their invariant loop levels",
)

# V38-AE: BlockPos stores Z in a contiguous PACKED_HORIZONTAL_LENGTH-bit field
# beginning at PACKED_Y_LENGTH. Advance that field by one per cell, and rebuild
# the key only when the masked Z field wraps so carry never leaks into X.
block_pos = read("game/src/main/java/net/minecraft/core/BlockPos.java")
for required in (
    "public static final int PACKED_HORIZONTAL_LENGTH = 1 + Mth.log2(Mth.smallestEncompassingPowerOfTwo(30000000));",
    "public static final int PACKED_Y_LENGTH = 64 - 2 * PACKED_HORIZONTAL_LENGTH;",
    "private static final int Z_OFFSET = PACKED_Y_LENGTH;",
    "private static final int X_OFFSET = PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH;",
    "node |= (x & PACKED_X_MASK) << X_OFFSET;",
    "node |= (y & PACKED_Y_MASK) << 0;",
    "return node | (z & PACKED_Z_MASK) << Z_OFFSET;",
):
    if required not in block_pos:
        raise SystemExit("BlockPos.asLong packed-coordinate layout changed; refusing incremental Z-key transform")

snapshot_builder = replace_once(
    snapshot_builder,
    "\t\tint cell = 0;\n\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {",
    "\t\tfinal long packedBlockPosZMask = (1L << BlockPos.PACKED_HORIZONTAL_LENGTH) - 1L;\n"
    "\t\tfinal long packedBlockPosZStep = 1L << BlockPos.PACKED_Y_LENGTH;\n"
    "\t\tfinal long packedBlockPosYMask = (1L << BlockPos.PACKED_Y_LENGTH) - 1L;\n"
    "\t\tfinal long packedBlockPosYStep = 1L;\n"
    "\t\tfinal long packedBlockPosXStep = 1L << (BlockPos.PACKED_Y_LENGTH + BlockPos.PACKED_HORIZONTAL_LENGTH);\n"
    "\t\tfinal long packedBlockPosYWrapStep = packedBlockPosYStep - (1L << BlockPos.PACKED_Y_LENGTH);\n"
    "\t\tfinal long packedBlockPosZWrapStep = packedBlockPosZStep - packedBlockPosXStep;\n"
    "\t\tint cell = 0;\n\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {",
    "prepare packed Z field mask and increment once per snapshot",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\t\t\tint blockY = volOriginY + y;\n\t\t\t\tfor (int z = 0; z < SectionSnapshot.VOLUME_DIM; ++z, ++cell) {",
    "\t\t\t\tint blockY = volOriginY + y;\n"
    "\t\t\t\tlong blockNode = BlockPos.asLong(blockX, blockY, volOriginZ);\n"
    "\t\t\t\tfor (int z = 0; z < SectionSnapshot.VOLUME_DIM; ++z, ++cell) {",
    "build one packed light key for each X/Y row",
)

# V38-AG: X is constant across an 18-cell slice. Build its initial row base
# once, then advance the low Y field by one between Z rows. Rebase at the
# 12-bit Y wrap so carry cannot corrupt the adjacent Z field.
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {\n"
    "\t\t\tint blockX = volOriginX + x;\n"
    "\t\t\tfor (int y = 0; y < SectionSnapshot.VOLUME_DIM; ++y) {\n"
    "\t\t\t\tint blockY = volOriginY + y;\n"
    "\t\t\t\tlong blockNode = BlockPos.asLong(blockX, blockY, volOriginZ);",
    "\t\tlong blockPosXBase = BlockPos.asLong(volOriginX, volOriginY, volOriginZ);\n"
    "\t\tfor (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x) {\n"
    "\t\t\tint blockX = volOriginX + x;\n"
    "\t\t\tif (x > 0) {\n"
    "\t\t\t\tblockPosXBase += packedBlockPosXStep;\n"
    "\t\t\t}\n"
    "\t\t\tlong blockPosRowBase = blockPosXBase;\n"
    "\t\t\tfor (int y = 0; y < SectionSnapshot.VOLUME_DIM; ++y) {\n"
    "\t\t\t\tint blockY = volOriginY + y;\n"
    "\t\t\t\tif (y > 0) {\n"
    "\t\t\t\t\tif ((((long)blockY) & packedBlockPosYMask) == 0L) {\n"
    "\t\t\t\t\t\tblockPosRowBase += packedBlockPosYWrapStep;\n"
    "\t\t\t\t\t} else {\n"
    "\t\t\t\t\t\tblockPosRowBase += packedBlockPosYStep;\n"
    "\t\t\t\t\t}\n"
    "\t\t\t\t}\n"
    "\t\t\t\tlong blockNode = blockPosRowBase;",
    "advance packed Y row base and rebase at 12-bit wrap",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\t\t\t\tlong blockNode = BlockPos.asLong(blockX, blockY, blockZ);\n",
    "",
    "remove per-cell BlockPos packing",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\t\t\t\tPackedLightNibbles.write(blockLight, skyLight, cell, bl, sl);",
    "\t\t\t\t\tPackedLightNibbles.write(blockLight, skyLight, cell, bl, sl);\n"
    "\t\t\t\t\tif (z + 1 < SectionSnapshot.VOLUME_DIM) {\n"
    "\t\t\t\t\t\tint nextBlockZ = blockZ + 1;\n"
    "\t\t\t\t\t\tif ((((long)nextBlockZ) & packedBlockPosZMask) == 0L) {\n"
    "\t\t\t\t\t\t\tblockNode += packedBlockPosZWrapStep;\n"
    "\t\t\t\t\t\t} else {\n"
    "\t\t\t\t\t\t\tblockNode += packedBlockPosZStep;\n"
    "\t\t\t\t\t\t}\n"
    "\t\t\t\t\t}",
    "advance packed BlockPos Z field and rebase on mask wrap",
)

snapshot_builder = replace_once(
    snapshot_builder,
    "scratch.blockEntityPositions.add(BlockPos.asLong(blockX, blockY, blockZ));",
    "scratch.blockEntityPositions.add(blockNode);",
    "reuse current packed light key for block-entity candidate position",
)

# V38-Q: setting an already-set tint mask bit is idempotent. Avoid a separate
# read/branch before the byte OR in the active per-cell snapshot tint loop.
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\t\tif ((mask[byteIndex] & bit) == 0) {
\t\t\t\tmask[byteIndex] |= (byte) bit;
\t\t\t}""",
    """\t\t\tmask[byteIndex] |= (byte) bit;""",
    "remove redundant conditional around idempotent tint bit write",
)

# V38-AP: maintain exact tint-mask populations while setting unique bits. This
# avoids four unconditional 729-byte popcount passes after each 18-cube snapshot.
tint_counter_rel = "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskCounter.java"
tint_counter_source = (engine_source_dir / "TintMaskCounter.java").read_text()
write(tint_counter_rel, tint_counter_source)

snapshot_builder = replace_once(
    snapshot_builder,
    "final TintCellCursor tintCellCursor = new TintCellCursor();",
    "final TintCellCursor tintCellCursor = new TintCellCursor();\n\t\tfinal int[] tintCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT];",
    "add four pooled tint population counters",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "+ 4 * Long.BYTES;",
    "+ 4 * Long.BYTES + SectionSnapshot.TINT_RESOLVER_COUNT * Integer.BYTES;",
    "include pooled tint counters in scratch byte accounting",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "this.paletteMap.clear();",
    "Arrays.fill(this.tintCounts, 0);\n\t\t\tthis.paletteMap.clear();",
    "reset pooled tint counters before each snapshot",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "markTintCell(tintMask[row], tintCell);",
    "if (TintMaskCounter.mark(tintMask[row], tintCell)) {\n\t\t\t\t\t\t\t\t\t\t++scratch.tintCounts[row];\n\t\t\t\t\t\t\t\t\t}",
    "count a tint cell only when its mask bit transitions from zero to one",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\tprivate static void markTintCell(final byte[] mask, final int cell) {\n\t\t\tint byteIndex = cell >> 3;\n\t\t\tint bit = 1 << (cell & 7);\n\t\t\tmask[byteIndex] |= (byte) bit;\n\t\t}",
    "",
    "remove obsolete unconditional mask marker",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "captureTintValues(tintMask[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ, scratch.tintCellCursor)",
    "captureTintValues(tintMask[r], scratch.tintCounts[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ, scratch.tintCellCursor)",
    "pass counted tint population into capture",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "static int[] captureTintValues(final byte[] mask, final BlockAndTintGetter region,",
    "static int[] captureTintValues(final byte[] mask, final int count, final BlockAndTintGetter region,",
    "accept pre-counted tint population",
)
snapshot_builder, tint_recount_removed = re.subn(
    r"\t\tint count = 0;\n\t\tfor \(int i = 0; i < mask\.length; \+\+i\) \{\n\t\t\tcount \+= Integer\.bitCount\(mask\[i\] & 0xFF\);\n\t\t\}\n",
    "",
    snapshot_builder,
    count=1,
)
if tint_recount_removed != 1:
    raise SystemExit(f"expected one post-scan tint-mask recount to remove, found {tint_recount_removed}")
snapshot_builder = replace_once(
    snapshot_builder,
    "\t\treturn row;",
    "\t\tif (next != count) {\n\t\t\tthrow new IllegalStateException(\"tint mask population changed during capture: expected \" + count + \", wrote \" + next);\n\t\t}\n\t\treturn row;",
    "retain an exact count-versus-capture invariant",
)
# V38-AQ: keep grow-only sparse tint buffers in Scratch and expose only their active prefix.
snapshot_builder = replace_once(
    snapshot_builder,
    "s.sparseTintValues = this.sparseTints;",
    "s.sparseTintValues = this.sparseTints;\n\t\t\ts.sparseTintValueCounts = this.tintCounts;",
    "bind active tint row counts to the snapshot",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "Arrays.fill(scratch.sparseTints, null);",
    "snapshot.sparseTintValues = null;\n\t\tsnapshot.sparseTintValueCounts = null;",
    "drop snapshot aliases but retain pooled tint row capacity",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "captureTintValues(tintMask[r], scratch.tintCounts[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ, scratch.tintCellCursor)",
    "captureTintValues(tintMask[r], scratch.tintCounts[r], sparseTints[r], region, pos, TINT_RESOLVERS[r], volOriginX, volOriginY, volOriginZ, scratch.tintCellCursor)",
    "pass reusable tint row capacity into capture",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "static int[] captureTintValues(final byte[] mask, final int count, final BlockAndTintGetter region,",
    "static int[] captureTintValues(final byte[] mask, final int count, final int[] reusableRow, final BlockAndTintGetter region,",
    "accept reusable tint row capacity",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "return EMPTY_TINTS;\n\t\t}\n\t\tint[] row = new int[count];",
    "return reusableRow == null ? EMPTY_TINTS : reusableRow;\n\t\t}\n\t\tint[] row = SparseTintRowBuffer.ensureCapacity(reusableRow, count);",
    "reuse retained tint buffers and keep them for empty rows",
)

snapshot_builder = replace_once(
    snapshot_builder,
    "s.blockStatePalette = null;",
    "s.blockStatePalette = null;\n\t\t\ts.blockStatePaletteCount = 0;",
    "clear palette prefix before scratch reuse",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "snapshot.blockStatePalette = null;",
    "snapshot.blockStatePalette = null;\n\t\tsnapshot.blockStatePaletteCount = 0;",
    "drop snapshot palette alias before returning scratch to pool",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "s.blockStatePalette = paletteList.toIntArray();",
    "s.blockStatePalette = paletteList.elements();\n\t\ts.blockStatePaletteCount = paletteList.size();",
    "reuse retained palette backing array instead of copying each snapshot",
)
write(snapshot_builder_rel, snapshot_builder)

snapshot_builder = replace_once(
    snapshot_builder,
    "s.blockEntityPositions = null;",
    "s.blockEntityPositions = null;\n\t\t\ts.blockEntityPositionCount = 0;",
    "reset block-entity buffer view before scratch reuse",
)
snapshot_builder = replace_once(
    snapshot_builder,
    "snapshot.blockEntityPositions = null;",
    "snapshot.blockEntityPositions = null;\n\t\tsnapshot.blockEntityPositionCount = 0;",
    "drop block-entity buffer alias before scratch release",
)
snapshot_builder = replace_once(
    snapshot_builder,
    """\t\ts.blockEntityPositions = scratch.blockEntityPositions.isEmpty()
\t\t\t\t? null : scratch.blockEntityPositions.toLongArray();""",
    """\t\tint blockEntityPositionCount = scratch.blockEntityPositions.size();
\t\ts.blockEntityPositionCount = blockEntityPositionCount;
\t\tif (blockEntityPositionCount == 0) {
\t\t\ts.blockEntityPositions = null;
\t\t} else {
\t\t\tlong[] positions = BlockEntityPositionBufferPool.acquire(blockEntityPositionCount);
\t\t\tSystem.arraycopy(scratch.blockEntityPositions.elements(), 0, positions, 0, blockEntityPositionCount);
\t\t\ts.blockEntityPositions = positions;
\t\t}""",
    "reuse bounded block-entity coordinate buffers instead of toLongArray allocations",
)

write(snapshot_builder_rel, snapshot_builder)

# Compile/run the bounded asynchronous block-entity candidate buffer pool regression.
block_entity_buffer_test_rel = "tools/v37-gpu-upload-budget-tests/BlockEntityPositionBufferPoolTest.java"
block_entity_buffer_test = (engine_source_dir / "BlockEntityPositionBufferPoolTest.java").read_text()
write(block_entity_buffer_test_rel, block_entity_buffer_test)
with tempfile.TemporaryDirectory(prefix="block-entity-position-pool-") as temp_dir:
    block_entity_buffer_helper_path = ROOT / block_entity_buffer_pool_rel
    block_entity_buffer_test_path = ROOT / block_entity_buffer_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(block_entity_buffer_helper_path), str(block_entity_buffer_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.BlockEntityPositionBufferPoolTest"],
        check=True,
    )
print("V38-AS bounded worker-retained block-entity position buffer pool regression passed.")

# Compile/run the bounded asynchronous block-entity candidate buffer pool regression.
block_entity_buffer_test_rel = "tools/v37-gpu-upload-budget-tests/BlockEntityPositionBufferPoolTest.java"
block_entity_buffer_test = (engine_source_dir / "BlockEntityPositionBufferPoolTest.java").read_text()
write(block_entity_buffer_test_rel, block_entity_buffer_test)
with tempfile.TemporaryDirectory(prefix="block-entity-position-pool-") as temp_dir:
    block_entity_buffer_helper_path = ROOT / block_entity_buffer_pool_rel
    block_entity_buffer_test_path = ROOT / block_entity_buffer_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(block_entity_buffer_helper_path), str(block_entity_buffer_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.BlockEntityPositionBufferPoolTest"],
        check=True,
    )
print("V38-AS bounded worker-retained block-entity position buffer pool regression passed.")

# Compile/run the exact production counter and exercise duplicate/random marks over all four rows.
tint_counter_test_rel = "tools/v37-gpu-upload-budget-tests/TintMaskCounterTest.java"
tint_counter_test = (engine_source_dir / "TintMaskCounterTest.java").read_text()
write(tint_counter_test_rel, tint_counter_test)
with tempfile.TemporaryDirectory(prefix="tint-mask-counter-") as temp_dir:
    counter_source_path = ROOT / tint_counter_rel
    counter_test_path = ROOT / tint_counter_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(counter_source_path), str(counter_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.TintMaskCounterTest"],
        check=True,
    )
print("V38-AP SectionSnapshotBuilder maintains tint-mask populations during marking and removes the four post-scan popcount passes.")
print("V38-AQ SectionSnapshotBuilder reuses grow-only sparse tint row buffers across the bounded scratch pool.")

# Compile/run sparse tint row reuse and active-prefix serialization.
sparse_tint_row_test_rel = "tools/v37-gpu-upload-budget-tests/SparseTintRowBufferTest.java"
sparse_tint_row_test = (engine_source_dir / "SparseTintRowBufferTest.java").read_text()
write(sparse_tint_row_test_rel, sparse_tint_row_test)
with tempfile.TemporaryDirectory(prefix="sparse-tint-row-buffer-") as temp_dir:
    sparse_tint_helper_path = ROOT / sparse_tint_row_buffer_rel
    sparse_tint_writer_path = ROOT / tint_mask_writer_rel
    sparse_tint_test_path = ROOT / sparse_tint_row_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir,
         str(sparse_tint_helper_path), str(sparse_tint_writer_path), str(sparse_tint_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.lax1dude.eaglercraft.v1_8.mesh.SparseTintRowBufferTest"],
        check=True,
    )
print("V38-AQ sparse tint row reuse and active-prefix serialization regression passed.")

# Compile/run exact palette-prefix encoding equivalence against reusable backing arrays.
palette_prefix_test_rel = "tools/v37-gpu-upload-budget-tests/PalettePrefixTest.java"
palette_prefix_test = (engine_source_dir / "PalettePrefixTest.java").read_text()
write(palette_prefix_test_rel, palette_prefix_test)
with tempfile.TemporaryDirectory(prefix="palette-prefix-") as temp_dir:
    palette_prefix_test_path = ROOT / palette_prefix_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(palette_prefix_test_path)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "PalettePrefixTest"], check=True)
print("V38-AR reusable palette active-prefix encoding regression passed.")

# Compile/run the exact tint-mask idempotence equivalence test.
tint_mask_test_rel = "tools/v37-gpu-upload-budget-tests/TintMaskIdempotenceTest.java"
tint_mask_test = (engine_source_dir / "TintMaskIdempotenceTest.java").read_text()
write(tint_mask_test_rel, tint_mask_test)
with tempfile.TemporaryDirectory(prefix="tint-mask-idempotence-") as temp_dir:
    tint_mask_test_path = ROOT / tint_mask_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(tint_mask_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir,
         "net.lax1dude.eaglercraft.v1_8.mesh.TintMaskIdempotenceTest"],
        check=True,
    )

write(snapshot_builder_rel, snapshot_builder)

# Compile/run the exact packed BlockPos Z-cursor equivalence and wrap regression.
packed_block_pos_test_rel = "tools/v37-gpu-upload-budget-tests/PackedBlockPosZCursorTest.java"
packed_block_pos_test = (engine_source_dir / "PackedBlockPosZCursorTest.java").read_text()
write(packed_block_pos_test_rel, packed_block_pos_test)
with tempfile.TemporaryDirectory(prefix="packed-block-pos-z-cursor-") as temp_dir:
    packed_block_pos_test_path = ROOT / packed_block_pos_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(packed_block_pos_test_path)],
        check=True,
    )
    subprocess.run(["java", "-cp", temp_dir, "PackedBlockPosZCursorTest"], check=True)

# Compile/run exact packed X/Y row-base plus Z-cursor equivalence and wrap regression.
packed_block_pos_xy_test_rel = "tools/v37-gpu-upload-budget-tests/PackedBlockPosXYRowBaseCursorTest.java"
packed_block_pos_xy_test = (engine_source_dir / "PackedBlockPosXYRowBaseCursorTest.java").read_text()
write(packed_block_pos_xy_test_rel, packed_block_pos_xy_test)
with tempfile.TemporaryDirectory(prefix="packed-block-pos-xy-row-base-") as temp_dir:
    packed_block_pos_xy_test_path = ROOT / packed_block_pos_xy_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(packed_block_pos_xy_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "PackedBlockPosXYRowBaseCursorTest"],
        check=True,
    )

# Compile/run the fully incremental X/Y/Z packed-position cursor equivalence test.
packed_block_pos_xyz_test_rel = "tools/v37-gpu-upload-budget-tests/PackedBlockPosXYZCursorTest.java"
packed_block_pos_xyz_test = (engine_source_dir / "PackedBlockPosXYZCursorTest.java").read_text()
write(packed_block_pos_xyz_test_rel, packed_block_pos_xyz_test)
with tempfile.TemporaryDirectory(prefix="packed-block-pos-xyz-cursor-") as temp_dir:
    packed_block_pos_xyz_test_path = ROOT / packed_block_pos_xyz_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(packed_block_pos_xyz_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "PackedBlockPosXYZCursorTest"],
        check=True,
    )

# V38-AA changes the snapshot center predicate from a direct isAir() call to
# the cached identity-run flag. Keep the older V34 source guard compatible
# with both forms so the legacy regression suite continues to validate the
# same block-entity candidate region.
v34_guard_rel = "tools/v34-block-entity-tests/source-guards.py"
v34_guard = read(v34_guard_rel)
v34_guard = replace_once(
    v34_guard,
    'center = builder.split("if (!state.isAir() && x > 0", 1)[1].split("long blockNode", 1)[0]',
    """center_marker = (
    "if (!lastPaletteStateIsAir && x > 0"
    if "if (!lastPaletteStateIsAir && x > 0" in builder
    else "if (!state.isAir() && x > 0"
)
center = builder.split(center_marker, 1)[1].split("long blockNode", 1)[0]""",
    "keep V34 block-entity source guard compatible with cached air predicate",
)

# V38-AC also moves the capability predicate behind a lazy BlockState-identity
# cache. Keep the V34 guard semantic: the cached value must come from
# hasBlockEntity(), must gate the candidate append, and must only refresh when
# the state identity changes. This accepts the legacy direct form as well.
be_message = "only BE-bearing block states are recorded"
be_lines = v34_guard.splitlines()
be_message_lines = [i for i, line in enumerate(be_lines) if be_message in line]
if len(be_message_lines) != 1:
    raise SystemExit(
        f"expected one V34 block-entity capability assertion, found {len(be_message_lines)}"
    )
message_line = be_message_lines[0]
call_start = -1
call_name = None
for i in range(message_line, max(-1, message_line - 5), -1):
    match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", be_lines[i])
    if match:
        call_start = i
        call_name = match.group(1)
        break
if call_start < 0 or call_name is None:
    raise SystemExit("could not identify V34 block-entity source-guard assertion helper")
call_end = message_line
while call_end < len(be_lines) - 1 and ")" not in be_lines[call_end]:
    call_end += 1
be_condition = (
    '("if (state.hasBlockEntity())" in center or '
    '("if (!lastCenterMetadataResolved)" in center '
    'and "lastCenterStateHasBlockEntity = state.hasBlockEntity();" in center '
    'and "if (lastCenterStateHasBlockEntity)" in center '
    'and "lastCenterMetadataResolved = false;" in builder '
    'and "lastCenterTintSources = blockColors.getTintSources(state);" in center)) '
    'and "scratch.blockEntityPositions.add" in center'
)
be_lines[call_start:call_end + 1] = [
    f'{ " " * (len(be_lines[call_start]) - len(be_lines[call_start].lstrip())) }'
    f'{call_name}("{be_message}", {be_condition})'
]
v34_guard = "\n".join(be_lines) + "\n"

# V38-AE advances the packed Z field from one row base, with a static
# BlockPos.asLong rebase only when the 26-bit Z field wraps. Preserve the V34
# guarantee that primitive packed coordinates are used without constructing
# one BlockPos object per sampled cell.
packed_message = "packed coordinates avoid BlockPos object creation"
packed_lines = v34_guard.splitlines()
packed_message_lines = [i for i, line in enumerate(packed_lines) if packed_message in line]
if len(packed_message_lines) != 1:
    raise SystemExit(
        f"expected one V34 packed-coordinate source assertion, found {len(packed_message_lines)}"
    )
packed_message_line = packed_message_lines[0]
packed_call_start = -1
packed_call_name = None
for i in range(packed_message_line, max(-1, packed_message_line - 5), -1):
    match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", packed_lines[i])
    if match:
        packed_call_start = i
        packed_call_name = match.group(1)
        break
if packed_call_start < 0 or packed_call_name is None:
    raise SystemExit("could not identify V34 packed-coordinate source-guard assertion helper")
packed_call_end = packed_message_line
while packed_call_end < len(packed_lines) - 1 and ")" not in packed_lines[packed_call_end]:
    packed_call_end += 1
packed_condition = (
    '("BlockPos.asLong(blockX, blockY, blockZ)" in builder or '
    '("long blockPosXBase = BlockPos.asLong(volOriginX, volOriginY, volOriginZ);" in builder '
    'and "blockPosXBase += packedBlockPosXStep;" in builder '
    'and "long blockPosRowBase = blockPosXBase;" in builder '
    'and "blockPosRowBase += packedBlockPosYWrapStep;" in builder '
    'and "blockPosRowBase += packedBlockPosYStep;" in builder '
    'and "long blockNode = blockPosRowBase;" in builder '
    'and "blockNode += packedBlockPosZWrapStep;" in builder '
    'and "blockNode += packedBlockPosZStep;" in builder '
    'and "blockLightReader.getLightValue(blockNode)" in builder '
    'and "skyLightReader.getLightValue(blockNode)" in builder)) '
    'and "new BlockPos(blockX, blockY, blockZ)" not in builder'
)
packed_lines[packed_call_start:packed_call_end + 1] = [
    f'{ " " * (len(packed_lines[packed_call_start]) - len(packed_lines[packed_call_start].lstrip())) }'
    f'{packed_call_name}("{packed_message}", {packed_condition})'
]
v34_guard = "\n".join(packed_lines) + "\n"

# V38-AS replaces the exact-size toLongArray copy with a leased, pooled buffer
# and carries its active count across CompileTask ownership. Preserve V34's
# original lifecycle checks against the new active-prefix/release contract.
v34_guard = replace_once(
    v34_guard,
    'check("candidate positions copied before scratch release", "scratch.blockEntityPositions.toLongArray()" in builder)',
    'check("candidate positions copied before scratch release", "BlockEntityPositionBufferPool.acquire(blockEntityPositionCount)" in builder and "System.arraycopy(scratch.blockEntityPositions.elements(), 0, positions, 0, blockEntityPositionCount)" in builder and "s.blockEntityPositions = positions;" in builder)',
    "accept pooled candidate array copy before scratch release",
)
v34_guard = replace_once(
    v34_guard,
    'check("result install resolves only captured candidates", "for (long packedPos : candidates)" in collect and "this.region.getBlockEntity(pos)" in collect)',
    'check("result install resolves only captured candidates", "for (int i = 0; i < candidateCount; ++i)" in collect and "this.region.getBlockEntity(pos)" in collect)',
    "accept active-prefix candidate iteration",
)
v34_guard = replace_once(
    v34_guard,
    'check("candidate array cleared before resolution", "this.workerBlockEntityPositions = null;" in collect)',
    'check("candidate array released after resolution", "this.releaseWorkerBlockEntityPositions();" in collect and "finally" in collect)',
    "accept idempotent candidate release after active-prefix resolution",
)
v34_guard = replace_once(
    v34_guard,
    'check("cancel releases retained candidates", "this.workerBlockEntityPositions = null;" in compile_task.split("public void cancel()", 1)[1])',
    'check("cancel releases retained candidates", "this.releaseWorkerBlockEntityPositions();" in compile_task.split("public void cancel()", 1)[1])',
    "accept pooled candidate release on cancellation",
)
v34_guard = replace_once(
    v34_guard,
    'check("normal retained-input cleanup releases candidates", "private void releaseRetainedInputs()" in compile_task and "this.workerBlockEntityPositions = null;" in compile_task.split("private void releaseRetainedInputs()", 1)[1].split("/** Reproduce", 1)[0])',
    'check("normal retained-input cleanup releases candidates", "private void releaseRetainedInputs()" in compile_task and "this.releaseWorkerBlockEntityPositions();" in compile_task.split("private void releaseRetainedInputs()", 1)[1].split("/** Reproduce", 1)[0])',
    "accept pooled candidate release on normal retained-input cleanup",
)
write(v34_guard_rel, v34_guard)

# Compile/run block-state identity-run palette ID cache test.
subprocess.run(
    ["python3", str(Path(__file__).resolve().parent / "test_v38_block_state_id_run_cache.py")],
    check=True,
)

# Compile/run tint-source list identity and resolver/offset metadata cache regressions.
subprocess.run(["python3", str(Path(__file__).resolve().parent / "test_v38_tint_source_cache.py")], check=True)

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
mesh_data = (root / "game/src/main/java/com/mojang/blaze3d/vertex/MeshData.java").read_text()
worker_region = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/WorkerRenderSectionRegion.java").read_text()
mesh_worker_runtime = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshWorkerRuntime.java").read_text()
mesh_result_codec = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshResultCodec.java").read_text()
mesh_job_codec = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/MeshJobCodec.java").read_text()
tint_mask_reader = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueReader.java").read_text()
tint_mask_value_row = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueRow.java").read_text()
tint_resolver_cache = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintResolverRowCache.java").read_text()
section_snapshot = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshot.java").read_text()
snapshot_builder = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/SectionSnapshotBuilder.java").read_text()
block_entity_pool = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/BlockEntityPositionBufferPool.java").read_text()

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
assert "private static final ChunkSectionLayer[] CHUNK_SECTION_LAYERS = ChunkSectionLayer.values();" in dispatcher, "dispatcher must cache the section layer enum array once"
assert dispatcher.count("ChunkSectionLayer.values()") == 1, "repeated enum values array allocation remains in dispatcher"
assert "ChunkSectionLayer[] layers = CHUNK_SECTION_LAYERS;" in dispatcher, "per-frame upload loop must reuse the static section layer array"
assert "for (ChunkSectionLayer layer : CHUNK_SECTION_LAYERS)" in dispatcher, "per-section upload completion must reuse the static section layer array"
assert "for (ChunkSectionLayer layer : results.renderedLayers.keySet())" in dispatcher, "worker result installation must iterate layer keys directly"
assert "results.renderedLayers.get(layer)" in dispatcher, "worker result mesh must be looked up by its iterated layer key"
assert "entrySet()" not in dispatcher, "worker result install path must not allocate Map.Entry wrappers"
assert "Map.Entry" not in dispatcher, "obsolete Map.Entry import remains"
assert "Int2ObjectOpenHashMap<SectionRenderDispatcher.RenderSection.CompileTask> workerInFlight = new Int2ObjectOpenHashMap<>();" in dispatcher, "worker in-flight jobs must use primitive int keys"
assert "Map<Integer, SectionRenderDispatcher.RenderSection.CompileTask>" not in dispatcher, "boxed worker in-flight key type remains"
assert "import java.util.HashMap;" not in dispatcher, "obsolete boxed HashMap import remains"
assert "workerInFlight.put(jobId, this)" in dispatcher, "worker job registration must use primitive-key map"
assert "this.workerInFlight.get(jobId)" in dispatcher, "worker callback lookup must use primitive-key map"
assert "this.workerInFlight.remove(wr.jobId)" in dispatcher, "worker result removal must use primitive-key map"
assert "MeshSortIndexWriter.writeToNative(pointer, startIndices, this.indexType == IndexType.INT);" in mesh_data, "native quad index output must use primitive writer"
assert "MeshSortIndexWriter.writeToBuffer(target, sorting.sort(this.centroids)," in mesh_data, "ByteBuffer quad index output must use primitive writer"
assert "MutableLong" not in mesh_data, "per-sort mutable-long allocation remains"
assert "IntConsumer" not in mesh_data, "per-index consumer lambda remains"
assert "if ((x | y | z) < 0 || x >= SectionSnapshot.VOLUME_DIM" in worker_region, "worker volume lookup must combine negative coordinate checks"
assert "if ((rx | ry | rz) < 0 || rx >= SectionSnapshot.TINT_DIM" in worker_region, "worker tint lookup must combine negative coordinate checks"
assert "private final TintResolverRowCache tintResolverRowCache = new TintResolverRowCache();" in worker_region, "worker region must own a reusable resolver identity cache"
assert "public TintMaskValueRow[] tintValueRows;" in section_snapshot, "snapshot must expose decoded worker tint row views"
assert "TintMaskValueRow[] tintValueRows = new TintMaskValueRow[SectionSnapshot.TINT_RESOLVER_COUNT];" in mesh_job_codec, "worker decoder must allocate row views rather than a dense int[][]"
assert "TintMaskValueRow row = TintMaskValueRow.readPresentValues(buf, mask, valueCount, SectionSnapshot.TINT_CELLS);" in mesh_job_codec, "decoder must select compact sparse or dense direct row storage"
assert "tintValueRows[r] = row;" in mesh_job_codec and "s.tintValueRows = tintValueRows;" in mesh_job_codec, "decoder must populate and retain all four row views"
assert "s.tints = null;" in mesh_job_codec, "worker snapshot must not retain the previous dense tint matrix"
assert "private TintMaskValueRow[] tintValueRows;" in worker_region and "this.tintValueRows = snap.tintValueRows;" in worker_region, "worker region must bind the decoded tint row views"
assert "this.tintValueRows = null;" in worker_region, "worker clear must release tint row view references"
assert "this.tintResolverRowCache.lookup(resolver, TINT_RESOLVERS, this.tintValueRows)" in worker_region, "resolver cache must bind the active tint row view"
assert "this.tintResolverRowCache.lastValues.get(cell)" in worker_region, "worker tint query must dispatch through the compact/dense row view"
assert "TintMaskValueRow lastValues;" in tint_resolver_cache and "this.lastValues = null;" in tint_resolver_cache, "resolver cache must drop row view references when reset"
assert "prefixCounts[byteIndex]" in tint_mask_value_row and "Integer.bitCount(maskByte & (bit - 1))" in tint_mask_value_row, "sparse tint random access must use byte-rank metadata"
assert "valueCount > (tintCellCount >>> 1)" in tint_mask_value_row, "high-density tint rows must keep direct indexing"
assert "int[] row = new int[SectionSnapshot.TINT_CELLS];" not in mesh_job_codec, "worker decoder still expands every tint row to 5,832 ints"
assert "this.tintResolverRowCache.lookup(resolver, TINT_RESOLVERS, this.tintValueRows)" in worker_region and "this.tintResolverRowCache.lastValues.get(cell)" in worker_region, "worker tint lookup must use cached compact tint-row views"
assert "this.tintResolverRowCache.reset();" in worker_region, "worker resolver cache must reset on load and clear"
assert "private static int resolverRow(" not in worker_region, "old four-way resolver identity chain remains"
assert "BiomeColors.GRASS_COLOR_RESOLVER" in worker_region and "BiomeColors.WATER_COLOR_RESOLVER" in worker_region, "cached resolver order must include all four tint resolvers"
assert "final class TintResolverRowCache" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintResolverRowCache.java").read_text(), "worker resolver cache helper was not overlaid"
assert "if (x < 0 || y < 0 || z < 0" not in worker_region, "separate worker volume negative checks remain"
assert "if (rx < 0 || ry < 0 || rz < 0" not in worker_region, "separate worker tint negative checks remain"
assert "indexWriter(" not in mesh_data and "writeIndices(" not in mesh_data, "legacy callback-based index writer remains"
assert "MeshData[] meshes = new MeshData[LAYERS.length]" not in mesh_result_codec, "temporary mesh array remains in result encoding"
assert "ByteBuffer[] vertexBuffers = new ByteBuffer[LAYERS.length]" not in mesh_result_codec, "temporary vertex view array remains in result encoding"
assert "mesh.vertexBufferSlice().size()" in mesh_result_codec, "result sizing must use the existing vertex result length"
assert "putBuffer(out, pos, mesh.vertexBuffer())" in mesh_result_codec, "result encoding must create the vertex view only in the write pass"
assert "int[] tintCounts = new int[SectionSnapshot.TINT_RESOLVER_COUNT]" not in mesh_job_codec, "per-job tint count scratch array remains"
assert "int tintCount0 = 0;" in mesh_job_codec and "int tintCount3 = 0;" in mesh_job_codec, "four scalar tint counters must be present"
assert "Integer.bitCount(s.tintMask[r][i] & 0xFF)" in mesh_job_codec, "dense tint fallback must retain mask counting"
assert "int activeCount = s.sparseTintValueCounts == null ? sparseRow.length : s.sparseTintValueCounts[r];" in mesh_job_codec, "sparse tint count must come from the active prefix, not backing capacity"
assert "s.sparseTintValueCounts.length != SectionSnapshot.TINT_RESOLVER_COUNT" in mesh_job_codec, "sparse tint active-count dimensions must be checked"
assert "sparseRow.length > SectionSnapshot.TINT_CELLS" in mesh_job_codec, "sparse tint row length must be bounded by the mask domain"
sparse_count_start = mesh_job_codec.index("if (sparseTints) {", mesh_job_codec.index("int tintCount = 0;"))
sparse_count_end = mesh_job_codec.index("} else {", sparse_count_start)
assert "Integer.bitCount" not in mesh_job_codec[sparse_count_start:sparse_count_end], "sparse encoding must not pre-count mask bytes"
assert "(tintCount0 + tintCount1 + tintCount2 + tintCount3) << 2" in mesh_job_codec, "exact job byte allocation must include every tint row"
assert "tintCounts[" not in mesh_job_codec, "legacy tint-count array reference remains after scalar conversion"
assert "rowTintCount" in mesh_job_codec and "buf.putShort((short) rowTintCount)" in mesh_job_codec, "row header must be written from the scalar count"
tint_values_start = mesh_job_codec.index("int rowTintCount =")
tint_values_end = mesh_job_codec.index("return buf.array();", tint_values_start)
tint_values_section = mesh_job_codec[tint_values_start:tint_values_end]
assert "TintMaskValueWriter.writePresentValues(buf, mask, row, sparseTints ? rowTintCount : row.length, sparseTints, SectionSnapshot.TINT_CELLS);" in tint_values_section, "job codec must serialize only active sparse tint values"
assert "for (int i = 0; i < SectionSnapshot.TINT_CELLS; ++i)" not in tint_values_section, "dense tint cell scan remains in job encoding"
tint_writer = (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintMaskValueWriter.java").read_text()
assert "Integer.numberOfTrailingZeros(bits)" in tint_writer and "bits &= bits - 1;" in tint_writer, "tint value writer must consume set bits in ascending order"
assert "int byteCount = Integer.bitCount(bits);" in tint_writer, "sparse writer must count populated bits in the same byte pass"
assert "byteCount > activeCount - next" in tint_writer and "if (next != activeCount)" in tint_writer, "sparse writer must validate the active prefix without serializing retained capacity"
assert "int fullBytes = tintCellCount >>> 3;" in tint_writer and "int tailBits = tintCellCount & 7;" in tint_writer, "tint mask byte prefix and partial tail must be split before iteration"
assert "if (cell < tintCellCount)" not in tint_writer, "per-set-bit tint cell bounds branch remains"
assert "sparse ? row[next++] : row[cell]" not in tint_writer, "per-set-bit sparse/dense mode branch remains"
decode_tints_start = mesh_job_codec.index("TintMaskValueRow[] tintValueRows = new TintMaskValueRow[SectionSnapshot.TINT_RESOLVER_COUNT];")
decode_tints_end = mesh_job_codec.index("s.tints = null;", decode_tints_start) + len("s.tints = null;")
decode_tints_section = mesh_job_codec[decode_tints_start:decode_tints_end]
assert "TintMaskValueRow.readPresentValues(buf, mask, valueCount, SectionSnapshot.TINT_CELLS)" in decode_tints_section, "job decoder must construct a compact/dense tint row view from each mask and active value count"
assert "tintValueRows[r] = row;" in decode_tints_section, "decoded tint row views must be stored in resolver order"
assert "s.tintValueRows = tintValueRows;" in decode_tints_section and "s.tints = null;" in decode_tints_section, "worker snapshots must retain row views instead of the dense tint matrix"
assert "int[] row = new int[SectionSnapshot.TINT_CELLS];" not in decode_tints_section, "legacy dense tint-row allocation remains in MeshJobCodec"
assert "for (int i = 0; i < SectionSnapshot.TINT_CELLS; ++i)" not in decode_tints_section, "legacy dense per-cell tint decode remains"
assert "actualCount" not in decode_tints_section, "separate tint mask bit-count pass remains"
assert "Integer.bitCount" not in decode_tints_section, "separate tint mask bit-count traversal remains"
assert "TintMaskValueReader.readPresentValues(in, mask, dense, valueCount, tintCellCount);" in tint_mask_value_row, "high-density compact-row fallback must use the proven dense decoder"
assert "valueCount > (tintCellCount >>> 1)" in tint_mask_value_row, "row view must retain density-based sparse/dense strategy selection"
assert "Arrays.fill(row, -1);" in tint_mask_reader, "dense fallback sparse path must initialize absent cells to -1"
assert "Integer.numberOfTrailingZeros(bits)" in tint_mask_reader and "bits &= bits - 1;" in tint_mask_reader, "dense fallback sparse decoding must visit set bits only"
assert "prefixCounts[byteIndex]" in tint_mask_value_row and "Integer.bitCount(maskByte & (bit - 1))" in tint_mask_value_row, "compact sparse tint lookups must use bounded byte-rank metadata"
assert "TINT_RESOLVER_COUNT = 4" in section_snapshot, "fixed tint-row storage requires exactly four resolver rows"
assert "public final class MeshSortIndexWriter" in (root / "game/src/main/java/com/mojang/blaze3d/vertex/MeshSortIndexWriter.java").read_text(), "primitive index writer helper was not overlaid"
coverage_check = dispatcher.index("tableCovered = MeshWorkerRuntime.ensureTableCoverage(snapshot.blockStatePalette, snapshot.blockStatePaletteCount);")
job_encode = dispatcher.index("jobBytes = tableCovered ? MeshJobCodec.encode(snapshot) : null;")
assert coverage_check < job_encode, "table coverage must be established before allocating the encoded job blob"
assert "jobBytes = MeshJobCodec.encode(snapshot);" not in dispatcher, "unconditional snapshot serialization remains on inline fallback path"
assert "Iterator<SectionRenderDispatcher.WorkerResult>" not in dispatcher, "worker result queue must not be linearly scanned"
assert "PackedLightNibbles.write(blockLight, skyLight, cell, bl, sl)" in snapshot_builder, "snapshot light writes must use overwrite-aware nibble packer"

assert "TintMaskCounter.mark(tintMask[row], tintCell)" in snapshot_builder, "snapshot builder must count newly-set tint mask bits"
assert "++scratch.tintCounts[row]" in snapshot_builder, "snapshot builder must increment a row counter only for new bits"
assert "Arrays.fill(this.tintCounts, 0)" in snapshot_builder, "pooled tint counters must reset before each snapshot"
assert "scratch.tintCounts[r]" in snapshot_builder, "sparse tint capture must use the incremental row population"
capture_start = snapshot_builder.index("static int[] captureTintValues(")
capture_end = snapshot_builder.index("\n\t}", capture_start) + 3
capture_method = snapshot_builder[capture_start:capture_end]
assert "Integer.bitCount" not in capture_method, "post-scan tint-mask population recount remains"
assert "next != count" in capture_method, "captured tint value count must match the tracked mask population"
x_loop = snapshot_builder.index("for (int x = 0; x < SectionSnapshot.VOLUME_DIM; ++x)")
x_value = snapshot_builder.index("int blockX = volOriginX + x;", x_loop)
y_loop = snapshot_builder.index("for (int y = 0; y < SectionSnapshot.VOLUME_DIM; ++y)", x_loop)
y_value = snapshot_builder.index("int blockY = volOriginY + y;", y_loop)
z_loop = snapshot_builder.index("for (int z = 0; z < SectionSnapshot.VOLUME_DIM; ++z, ++cell)", y_loop)
z_value = snapshot_builder.index("int blockZ = volOriginZ + z;", z_loop)
assert x_loop < x_value < y_loop < y_value < z_loop < z_value, "world coordinates must be computed at their outermost invariant loop level"
snapshot_build_start = snapshot_builder.index("public static SectionSnapshot build(")
snapshot_build_end = snapshot_builder.index("static int[] captureTintValues(", snapshot_build_start)
snapshot_build_method = snapshot_builder[snapshot_build_start:snapshot_build_end]
assert "getFluidState()" not in snapshot_build_method, "per-cell fluid query remains after the fluidless-section gate"
assert "Fluids.WATER" not in snapshot_build_method, "water tint mask is redundantly checked inside worker snapshot building"
assert "for (byte[] mask : this.tintMask)" in snapshot_builder and "Arrays.fill(mask, (byte) 0)" in snapshot_builder, "tint masks must still be cleared before the water row is left empty"
fluid_gate = dispatcher.index("if (SectionSnapshotBuilder.sectionHasFluid(this.region, sx, sy, sz))")
snapshot_build_call = dispatcher.index("SectionSnapshot snapshot = SectionSnapshotBuilder.build(")
assert fluid_gate < snapshot_build_call, "fluid gate must remain before the worker snapshot build"
build_call_sites = []
for source_file in (root / "game/src/main/java").rglob("*.java"):
    if "SectionSnapshotBuilder.build(" in source_file.read_text():
        build_call_sites.append(source_file)
assert len(build_call_sites) == 1 and build_call_sites[0].name == "SectionRenderDispatcher.java", "snapshot builder has a new caller outside the fluid-gated worker dispatch path"
assert "Arrays.fill(this.blockLight" not in snapshot_builder, "redundant block-light scratch clear remains"
assert "Arrays.fill(this.skyLight" not in snapshot_builder, "redundant sky-light scratch clear remains"
assert "Arrays.fill(this.biomeQuartIds" not in snapshot_builder, "constant-zero biome IDs should not be cleared each snapshot"
assert not re.search(r"\b(?:this\.)?biomeQuartIds\s*\[[^\]]+\]\s*(?:=|\+=|\|=|&=)", snapshot_builder), "biome ID scratch must remain immutable zeroes"
assert "Arrays.fill(this.sparseTints" not in snapshot_builder, "sparse tint references should not be cleared twice"
assert "snapshot.sparseTintValues = null;" in snapshot_builder and "snapshot.sparseTintValueCounts = null;" in snapshot_builder, "release must drop snapshot aliases while retaining pooled row buffers"
assert "SparseTintRowBuffer.ensureCapacity(reusableRow, count)" in snapshot_builder, "capture must reuse retained sparse tint storage"
assert "s.sparseTintValueCounts = this.tintCounts;" in snapshot_builder, "snapshot must carry exact active row counts"
assert "Arrays.fill(scratch.sparseTints, null)" not in snapshot_builder, "release must not discard reusable row capacity"
assert "sparseTints[r] = captureTintValues" in snapshot_builder, "every sparse tint row must be overwritten during build"
assert "BlockState lastPaletteState = null;" in snapshot_builder, "snapshot builder must initialize its palette ID identity cache"
assert "int lastPaletteIndex = -1;" in snapshot_builder, "snapshot builder must initialize the palette-index run cache"
assert "if (state != lastPaletteState)" in snapshot_builder, "palette ID cache must key by block-state identity"
assert "lastPaletteId = Block.getId(state);" in snapshot_builder, "global block ID must refresh on state identity changes"
assert "int id = lastPaletteId;" in snapshot_builder, "snapshot cell must use cached global block ID"
assert "boolean lastPaletteStateIsAir = true;" in snapshot_builder, "snapshot builder must initialize cached air-state flag"
assert "lastPaletteStateIsAir = state.isAir();" in snapshot_builder, "air state must refresh on palette identity changes"
snapshot_scan_start = snapshot_builder.index("int cell = 0;")
snapshot_scan_end = snapshot_builder.index("s.blockStatePalette = paletteList.elements();", snapshot_scan_start)
snapshot_scan = snapshot_builder[snapshot_scan_start:snapshot_scan_end]
assert "s.blockStatePaletteCount = paletteList.size();" in snapshot_builder, "snapshot must publish the active palette prefix"
assert "paletteList.toIntArray()" not in snapshot_builder, "per-snapshot palette array copy remains"
assert "s.blockStatePaletteCount = 0;" in snapshot_builder and "snapshot.blockStatePaletteCount = 0;" in snapshot_builder, "palette view must be cleared on prepare and release"
assert "int p = s.blockStatePaletteCount;" in mesh_job_codec, "codec must use the active palette count"
assert "s.blockStatePaletteCount = p;" in mesh_job_codec, "decoder must set the exact worker palette count"
assert "ensureTableCoverage(final int[] paletteIds, final int paletteCount)" in mesh_worker_runtime, "model table coverage must accept active palette count"
assert "for (int i = 0; i < paletteCount; ++i)" in mesh_worker_runtime, "table coverage must ignore unused palette capacity"
assert "this.activePaletteLength = paletteCount;" in worker_region, "worker region must load only active palette IDs"
block_pos = (root / "game/src/main/java/net/minecraft/core/BlockPos.java").read_text()
assert "public static final int PACKED_HORIZONTAL_LENGTH = 1 + Mth.log2(Mth.smallestEncompassingPowerOfTwo(30000000));" in block_pos, "BlockPos horizontal packed width changed"
assert "public static final int PACKED_Y_LENGTH = 64 - 2 * PACKED_HORIZONTAL_LENGTH;" in block_pos, "BlockPos Y packed width changed"
assert "private static final int Z_OFFSET = PACKED_Y_LENGTH;" in block_pos, "BlockPos Z offset must follow Y field"
assert "private static final int X_OFFSET = PACKED_Y_LENGTH + PACKED_HORIZONTAL_LENGTH;" in block_pos, "BlockPos X offset must follow Z field"
assert "return node | (z & PACKED_Z_MASK) << Z_OFFSET;" in block_pos, "BlockPos Z field packing implementation changed"
assert "final long packedBlockPosZMask = (1L << BlockPos.PACKED_HORIZONTAL_LENGTH) - 1L;" in snapshot_builder, "snapshot builder must use exact BlockPos Z mask"
assert "final long packedBlockPosZStep = 1L << BlockPos.PACKED_Y_LENGTH;" in snapshot_builder, "snapshot builder must step by the exact BlockPos Z offset"
assert "final long packedBlockPosYMask = (1L << BlockPos.PACKED_Y_LENGTH) - 1L;" in snapshot_builder, "snapshot builder must use exact BlockPos Y mask"
assert "final long packedBlockPosYStep = 1L;" in snapshot_builder, "snapshot builder must increment the least-significant Y field bit"
assert "final long packedBlockPosXStep = 1L << (BlockPos.PACKED_Y_LENGTH + BlockPos.PACKED_HORIZONTAL_LENGTH);" in snapshot_builder, "snapshot builder must advance the high X field by its exact offset"
assert "final long packedBlockPosYWrapStep = packedBlockPosYStep - (1L << BlockPos.PACKED_Y_LENGTH);" in snapshot_builder, "Y wrap delta must cancel carry into Z"
assert "final long packedBlockPosZWrapStep = packedBlockPosZStep - packedBlockPosXStep;" in snapshot_builder, "Z wrap delta must cancel carry into X"
assert "long blockPosXBase = BlockPos.asLong(volOriginX, volOriginY, volOriginZ);" in snapshot_scan, "one exact packed base must initialize each snapshot volume"
assert snapshot_scan.count("BlockPos.asLong(") == 1, "snapshot volume must not repack coordinates after the initial base"
assert "if (x > 0)" in snapshot_scan, "subsequent X slices must advance the high packed field"
assert "blockPosXBase += packedBlockPosXStep;" in snapshot_scan, "X slices must increment the topmost packed field"
assert "long blockPosRowBase = blockPosXBase;" in snapshot_scan, "Y cursor must start from the current X base"
assert "if (y > 0)" in snapshot_scan, "subsequent Y rows must advance the shared row base"
assert "if ((((long)blockY) & packedBlockPosYMask) == 0L)" in snapshot_scan, "Y field wrap must be detected exactly"
assert "blockPosRowBase += packedBlockPosYWrapStep;" in snapshot_scan, "Y wrap delta must clear the field without carrying into Z"
assert "blockPosRowBase += packedBlockPosYStep;" in snapshot_scan, "normal Y rows must increment the packed Y field"
assert "long blockNode = blockPosRowBase;" in snapshot_scan, "each Z row must start from the incremental X/Y base"
assert "blockNode += packedBlockPosZWrapStep;" in snapshot_scan, "Z wrap delta must clear the field without carrying into X"
assert "blockNode += packedBlockPosZStep;" in snapshot_scan, "normal Z cells must increment the packed Z field"
assert "BlockPos.asLong(blockX, blockY, volOriginZ)" not in snapshot_scan, "per-Y-row BlockPos rebasing remains"
assert "BlockPos.asLong(blockX, blockY, nextBlockZ)" not in snapshot_scan, "per-Z-cell wrap packing remains"
assert "blockNode += packedBlockPosZStep;" in snapshot_scan, "normal Z steps must increment the packed key"
assert "blockNode += packedBlockPosZWrapStep;" in snapshot_scan, "wrapped Z field must use a carry-cancelling step without packing"
assert "long blockNode = BlockPos.asLong(blockX, blockY, blockZ);" not in snapshot_scan, "per-cell BlockPos.asLong call remains"
assert "blockLightReader.getLightValue(blockNode)" in snapshot_scan and "skyLightReader.getLightValue(blockNode)" in snapshot_scan, "both light layers must share the same incremental key"
assert "scratch.blockEntityPositions.add(blockNode);" in snapshot_scan, "block-entity positions must reuse the current packed cell key"
assert "scratch.blockEntityPositions.add(BlockPos.asLong(blockX, blockY, blockZ));" not in snapshot_scan, "duplicate block-entity position packing remains"
assert "lastPaletteIndex = paletteMap.get(paletteId);" in snapshot_scan, "palette map lookup must occur on state identity changes"
assert snapshot_scan.count("lastPaletteIndex = paletteMap.get(paletteId);") == 1, "palette index lookup must have one identity-run cache site"
assert "indices[cell] = lastPaletteIndex;" in snapshot_scan, "snapshot cell must use the cached palette index"
assert "int pi = paletteMap.get(id);" not in snapshot_scan, "per-cell palette map lookup remains"
assert "if (!lastPaletteStateIsAir && x > 0" in snapshot_scan, "center cell predicate must use cached air-state flag"
assert snapshot_scan.count("lastPaletteStateIsAir = state.isAir();") == 1, "air-state lookup must occur only in the palette identity-change branch"
assert "if (!state.isAir()" not in snapshot_scan, "per-cell isAir predicate remains in snapshot loop"
assert "boolean lastCenterMetadataResolved = false;" in snapshot_builder, "snapshot builder must initialize the shared center-metadata cache"
assert "lastCenterMetadataResolved = false;" in snapshot_scan, "center metadata cache must reset on palette identity changes"
assert "if (!lastCenterMetadataResolved)" in snapshot_scan, "center metadata must initialize lazily on an eligible cell"
assert snapshot_scan.count("if (!lastCenterMetadataResolved)") == 1, "block-entity and tint metadata must share one initialization gate"
assert "lastCenterStateHasBlockEntity = state.hasBlockEntity();" in snapshot_scan, "shared metadata gate must cache block-entity capability"
assert "lastCenterTintSources = blockColors.getTintSources(state);" in snapshot_scan, "shared metadata gate must cache tint sources"
assert "scratch.tintSourceMetadata.update(lastCenterTintSources, state, TINT_RESOLVERS);" in snapshot_scan, "shared metadata gate must refresh resolver rows and offsets"
assert "if (lastCenterStateHasBlockEntity)" in snapshot_scan, "cached block-entity capability must gate candidate positions"
assert "List<BlockTintSource> sources = lastCenterTintSources;" in snapshot_scan, "tint loop must use the shared cached source list"
assert "BlockState lastBlockEntityState = null;" not in snapshot_builder, "separate block-entity state cache remains"
assert "BlockState lastTintState = null;" not in snapshot_builder, "separate tint-source state cache remains"
assert "if (state != lastBlockEntityState)" not in snapshot_builder, "separate block-entity identity comparison remains"
assert "if (state != lastTintState)" not in snapshot_builder, "separate tint-source identity comparison remains"
assert "if (state.hasBlockEntity())" not in snapshot_scan, "per-cell block-entity capability lookup remains"
assert "List<BlockTintSource> sources = blockColors.getTintSources(state);" not in snapshot_builder, "per-cell tint-source map lookup remains in the scan"
assert "int id = Block.getId(state);" not in snapshot_builder, "per-cell global block ID lookup remains"
assert "int row = scratch.tintSourceMetadata.resolverRow(i);" in snapshot_builder, "per-cell resolver row must use cached metadata"
assert "int tintY = y + scratch.tintSourceMetadata.yOffset(i);" in snapshot_builder, "per-cell Y offset must use cached metadata"
assert "final TintCellCursor tintCellCursor = new TintCellCursor();" in snapshot_builder, "pooled scratch must retain one tint coordinate cursor"
assert "scratch.tintCellCursor" in snapshot_builder, "all sparse tint rows must share the pooled cursor"
assert "cursor.advanceTo(tc);" in snapshot_builder, "sparse tint capture must advance coordinates incrementally"
assert "tc % SectionSnapshot.TINT_DIM" not in snapshot_builder, "per-cell Z modulo decode remains in sparse tint capture"
assert "tc / SectionSnapshot.TINT_DIM" not in snapshot_builder, "per-cell Y division decode remains in sparse tint capture"
assert "final class TintCellCursor" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/TintCellCursor.java").read_text(), "incremental tint cursor helper was not overlaid"
assert "resolverRow(source.biomeColorResolver())" not in snapshot_builder, "per-cell resolver identity scan remains"
assert "source.biomeColorYOffset(state)" not in snapshot_builder, "per-cell tint offset lookup remains"
assert "private static int resolverRow(" not in snapshot_builder, "obsolete builder-local resolver scan remains"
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
assert "public int blockEntityPositionCount;" in section_snapshot, "snapshot must carry the active block-entity position count"
assert "BlockEntityPositionBufferPool.acquire(blockEntityPositionCount)" in snapshot_builder, "snapshot builder must acquire a bounded retained candidate buffer"
assert "scratch.blockEntityPositions.elements()" in snapshot_builder and "System.arraycopy" in snapshot_builder, "snapshot builder must copy only the active candidate prefix into the lease"
assert "scratch.blockEntityPositions.toLongArray()" not in snapshot_builder, "per-snapshot block-entity position array allocation remains"
assert "s.blockEntityPositionCount = blockEntityPositionCount;" in snapshot_builder, "snapshot builder must publish the active candidate count"
assert "snapshot.blockEntityPositionCount = 0;" in snapshot_builder, "snapshot release must clear the candidate count alias"
assert "private int workerBlockEntityPositionCount;" in dispatcher, "CompileTask must retain the candidate active count"
assert "blockEntityPositionCount = snapshot.blockEntityPositionCount;" in dispatcher, "dispatch must capture the active count before snapshot release"
assert "blockEntityPositionsTransferred" in dispatcher and "if (!blockEntityPositionsTransferred)" in dispatcher, "dispatcher must release leases on every fallback or exception path"
assert "BlockEntityPositionBufferPool.release(blockEntityPositions);" in dispatcher, "untransferred candidate leases must return to the pool"
assert "for (int i = 0; i < candidateCount; ++i)" in dispatcher, "block-entity collection must ignore spare candidate capacity"
assert "BlockEntityPositionBufferPool.release(candidates);" in dispatcher, "completed/cancelled CompileTasks must return candidate buffers"
assert "this.releaseWorkerBlockEntityPositions();" in dispatcher, "retained input release and cancellation must share the idempotent pool return path"
assert "MAX_POOL_ENTRIES = 64" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/BlockEntityPositionBufferPool.java").read_text(), "candidate buffer pool entry count must remain bounded"
assert "MAX_RETAINED_CAPACITY = 256" in (root / "game/src/main/java/net/lax1dude/eaglercraft/v1_8/mesh/BlockEntityPositionBufferPool.java").read_text(), "candidate buffer retained capacity must remain bounded"
assert "public int blockEntityPositionCount;" in section_snapshot, "snapshot must carry the active candidate-position prefix"
assert "BlockEntityPositionBufferPool.acquire(blockEntityPositionCount)" in snapshot_builder, "snapshot builder must acquire pooled candidate storage"
assert "System.arraycopy(scratch.blockEntityPositions.elements(), 0, positions, 0, blockEntityPositionCount)" in snapshot_builder, "builder must copy only the active candidate positions"
assert "scratch.blockEntityPositions.toLongArray()" not in snapshot_builder, "per-snapshot candidate array copy remains"
assert "s.blockEntityPositionCount = blockEntityPositionCount;" in snapshot_builder, "snapshot must publish its candidate count"
assert "snapshot.blockEntityPositionCount = 0;" in snapshot_builder, "snapshot release must drop the active candidate count"
assert "private int workerBlockEntityPositionCount;" in dispatcher, "CompileTask must retain the candidate active prefix"
assert "blockEntityPositionCount = snapshot.blockEntityPositionCount;" in dispatcher, "dispatch must capture candidate count before snapshot release"
assert "blockEntityPositionsTransferred" in dispatcher and "if (!blockEntityPositionsTransferred)" in dispatcher, "dispatch must transfer candidate buffer ownership only after submit"
assert "BlockEntityPositionBufferPool.release(blockEntityPositions);" in dispatcher, "untransferred candidate buffers must return to the pool on fallback/error"
assert dispatcher.index("this.workerBlockEntityPositions = blockEntityPositions;") < dispatcher.index("SectionRenderDispatcher.this.workerInFlight.put(jobId, this);"), "CompileTask must publish leased inputs before worker completion can be routed"
assert "this.workerBlockEntityPositionCount = 0;" in dispatcher, "candidate active count must be cleared on every task cleanup"
candidate_start = dispatcher.index("private List<BlockEntity> collectBlockEntities()")
candidate_end = dispatcher.index("void releaseWorkerBlockEntityPositions()", candidate_start)
candidate_method = dispatcher[candidate_start:candidate_end]
assert "finally" in candidate_method and "this.releaseWorkerBlockEntityPositions();" in candidate_method, "candidate buffer must be returned even when block-entity lookup fails"
assert "int candidateCount = this.workerBlockEntityPositionCount;" in candidate_method, "worker result must read the active candidate prefix"
assert "for (int i = 0; i < candidateCount; ++i)" in candidate_method, "candidate collection must iterate only active positions"
assert "candidates.length" not in candidate_method, "candidate collection must not treat spare capacity as valid positions"
assert "BlockEntityPositionBufferPool.release(candidates);" in dispatcher, "task completion/cancellation must release candidate arrays"
assert "this.releaseWorkerBlockEntityPositions();" in dispatcher, "task cleanup paths must use one idempotent pool-return method"
assert "MAX_POOL_ENTRIES = 64" in block_entity_pool and "MAX_RETAINED_CAPACITY = 256" in block_entity_pool, "candidate array retention must stay bounded"
print("V38 progressive upload, V38-B result fairness, and V38-C upload round-robin source guards PASS")
'''
write(guards_rel, guards)

# V38-AJ: avoid the no-op endLastVertex() call for a completed non-line vertex.
# The call is still required for incomplete generic vertices (validation) and
# for LINES (which duplicates the preceding vertex).
buffer_builder_rel = "game/src/main/java/com/mojang/blaze3d/vertex/BufferBuilder.java"
buffer_builder = read(buffer_builder_rel)
buffer_builder = replace_once(
    buffer_builder,
    """   private long beginVertex() {
      this.ensureBuilding();
      this.endLastVertex();""",
    """   private long beginVertex() {
      this.ensureBuilding();
      if (this.elementsToFill != 0 || (this.vertices != 0 && this.primitiveTopology == PrimitiveTopology.LINES)) {
         this.endLastVertex();
      }""",
    "skip completed non-line vertex finalization no-op",
)
write(buffer_builder_rel, buffer_builder)
buffer_builder_begin = buffer_builder.split("private long beginVertex()", 1)[1].split("private long beginElement", 1)[0]
assert "if (this.elementsToFill != 0 || (this.vertices != 0 && this.primitiveTopology == PrimitiveTopology.LINES))" in buffer_builder_begin, "BufferBuilder must guard endLastVertex by incomplete fields or line duplication"
assert buffer_builder_begin.count("this.endLastVertex();") == 1, "BufferBuilder beginVertex must retain one guarded endLastVertex call"

# Compile and run the vertex-boundary behavior matrix against the exact fast-path predicate.
buffer_boundary_test_rel = "tools/v37-gpu-upload-budget-tests/BufferBuilderVertexBoundaryTest.java"
buffer_boundary_test = (engine_source_dir / "BufferBuilderVertexBoundaryTest.java").read_text()
write(buffer_boundary_test_rel, buffer_boundary_test)
with tempfile.TemporaryDirectory(prefix="buffer-builder-vertex-boundary-") as temp_dir:
    buffer_boundary_test_path = ROOT / buffer_boundary_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(buffer_boundary_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "BufferBuilderVertexBoundaryTest"],
        check=True,
    )
print("V38-AJ BufferBuilder skips completed non-line endLastVertex no-ops while preserving incomplete validation and line duplication.")

# V38-AL: a single vertex slice can be submitted directly with one GPU write,
# bypassing the intermediate CPU scratch copy while keeping the same write-call count.
vertex_scatter_policy_rel = "game/src/main/java/net/minecraft/client/renderer/VertexScatterUploadPolicy.java"
vertex_scatter_policy = (engine_source_dir / "VertexScatterUploadPolicy.java").read_text()
write(vertex_scatter_policy_rel, vertex_scatter_policy)

staged_vertex_buffer_rel = "game/src/main/java/net/minecraft/client/renderer/StagedVertexBuffer.java"
staged_vertex_buffer = read(staged_vertex_buffer_rel)
staged_vertex_buffer = replace_once(
    staged_vertex_buffer,
    """      int vertexBytes = 0;
      for (StagedVertexBuffer.Draw draw : draws) {
         if (!draw.isEmpty()) {
            vertexBytes = Math.max(vertexBytes, draw.vertexOffset + draw.vertexBufferSize);
         }
      }

      ByteBuffer scratch = this.directUploadScratch(vertexBytes);
      for (StagedVertexBuffer.Draw draw : draws) {
         if (!draw.isEmpty()) {
            scratch.position(draw.vertexOffset);
            for (ByteBufferBuilder.Result slice : draw.vertexBufferSlices) {
               scratch.put(slice.byteBuffer());
            }
         }
      }
      scratch.position(0);
      scratch.limit(vertexBytes);
      commandEncoder.writeToBuffer(vertexGpuBuffer.slice(0L, vertexBytes), scratch);""",
    """      int vertexBytes = 0;
      int vertexSliceCount = 0;
      StagedVertexBuffer.Draw singleSliceDraw = null;
      ByteBufferBuilder.Result singleSliceResult = null;
      for (StagedVertexBuffer.Draw draw : draws) {
         if (!draw.isEmpty()) {
            vertexBytes = Math.max(vertexBytes, draw.vertexOffset + draw.vertexBufferSize);
            for (ByteBufferBuilder.Result slice : draw.vertexBufferSlices) {
               if (++vertexSliceCount == 1) {
                  singleSliceDraw = draw;
                  singleSliceResult = slice;
               }
            }
         }
      }

      ByteBuffer scratch;
      if (VertexScatterUploadPolicy.useSingleSliceScatter(vertexSliceCount)) {
         StagedVertexBuffer.Draw oneDraw = Objects.requireNonNull(singleSliceDraw);
         ByteBuffer singleSlice = Objects.requireNonNull(singleSliceResult).byteBuffer();
         int singleSliceBytes = singleSlice.remaining();
         if (singleSliceBytes != oneDraw.vertexBufferSize
               || vertexBytes != oneDraw.vertexOffset + singleSliceBytes) {
            throw new IllegalStateException("single-slice vertex upload size does not match draw layout");
         }
         commandEncoder.writeToBuffer(vertexGpuBuffer.slice(oneDraw.vertexOffset, singleSliceBytes), singleSlice);
      } else {
         scratch = this.directUploadScratch(vertexBytes);
         for (StagedVertexBuffer.Draw draw : draws) {
            if (!draw.isEmpty()) {
               scratch.position(draw.vertexOffset);
               for (ByteBufferBuilder.Result slice : draw.vertexBufferSlices) {
                  scratch.put(slice.byteBuffer());
               }
            }
         }
         scratch.position(0);
         scratch.limit(vertexBytes);
         commandEncoder.writeToBuffer(vertexGpuBuffer.slice(0L, vertexBytes), scratch);
      }""",
    "use single-slice zero-copy GPU upload while retaining packed multi-slice fallback",
)
write(staged_vertex_buffer_rel, staged_vertex_buffer)
assert "VertexScatterUploadPolicy.useSingleSliceScatter(vertexSliceCount)" in staged_vertex_buffer, "single-slice scatter policy must gate the direct source-buffer upload"
assert "vertexGpuBuffer.slice(oneDraw.vertexOffset, singleSliceBytes)" in staged_vertex_buffer, "single-slice upload must write to the draw's exact packed destination offset"
assert "scratch.put(slice.byteBuffer())" in staged_vertex_buffer, "multi-slice packed fallback must remain available"
assert staged_vertex_buffer.count("commandEncoder.writeToBuffer(") >= 2, "direct upload must retain both scatter and packed vertex writes"
# Compile and run the policy regression against the helper written into the source tree.
vertex_scatter_test_rel = "tools/v37-gpu-upload-budget-tests/VertexScatterUploadPolicyTest.java"
vertex_scatter_test = (engine_source_dir / "VertexScatterUploadPolicyTest.java").read_text()
write(vertex_scatter_test_rel, vertex_scatter_test)
with tempfile.TemporaryDirectory(prefix="vertex-scatter-upload-policy-") as temp_dir:
    policy_source_path = ROOT / vertex_scatter_policy_rel
    policy_test_path = ROOT / vertex_scatter_test_rel
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(policy_source_path), str(policy_test_path)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "net.minecraft.client.renderer.VertexScatterUploadPolicyTest"],
        check=True,
    )
print("V38-AL StagedVertexBuffer uploads one vertex slice directly with one GPU write and retains the multi-slice packed fallback.")

print("V38 progressive GPU uploads, bounded worker-result fairness, and per-arena upload round-robin applied.")
print("V38 packed-light nibble overwrite path applied; redundant scratch clears removed.")
print("V38 snapshot scratch reset elimination applied; biome IDs remain zero and sparse tint rows are fully overwritten.")
print("V38 per-state tint metadata cache applied; resolver rows and offsets are precomputed on state changes.")
print("V38-Z SectionSnapshotBuilder caches Block.getId across contiguous identical BlockState identities.")
print("V38-AA SectionSnapshotBuilder caches isAir alongside Block.getId across contiguous identical BlockState identities.")
print("V38-AB SectionSnapshotBuilder caches palette indices alongside Block IDs and air flags across contiguous identical BlockState identities.")
print("V38-AC SectionSnapshotBuilder caches block-entity capability for consecutive interior BlockState identity runs.")
print("V38-AD SectionSnapshotBuilder shares one lazy center-state metadata gate for block entities and tint sources.")
print("V38-H consecutive block-state tint-source cache applied.")
print("V38 incremental tint-cell coordinate cursor applied to sparse tint capture.")
print("V38 model-table coverage gate moved ahead of job serialization; inline fallback skips worker blob allocation.")
print("V38-K translucent quad indices now use allocation-free primitive writers.")
print("V38-L skipped per-cell fluid reads after the prechecked fluidless-section gate.")
print("V38-M MeshResultCodec sizes vertex payloads from Result metadata and removes temporary per-result arrays.")
print("V38-N snapshot world X/Y coordinate additions hoisted to outer loops.")
print("V38-AE SectionSnapshotBuilder advances packed light-position Z keys per X/Y row with exact carry-safe masked-wrap deltas.")
print("V38-AF SectionSnapshotBuilder reuses the current packed cell key for block-entity candidate positions.")
print("V38-AG SectionSnapshotBuilder advances the packed Y field between Z rows and cancels 12-bit wrap carry arithmetically.")
print("V38-AH SectionSnapshotBuilder advances X/Y/Z packed fields from one per-volume base with carry-safe wrap deltas.")
print("V38-O MeshJobCodec stores the four tint row counts in scalars while retaining mask validation.")
print("V38-O MeshJobCodec keeps four tint counts in scalar locals; per-job count array removed.")
print("V38-AI MeshJobCodec uses sparse value-row lengths for exact tint sizing and validates counts during set-bit serialization.")
print("V38-P worker volume and tint lookups combine the negative coordinate checks.")
print("V38-R MeshJobCodec serializes tint values by set-bit iteration instead of a dense 5,832-cell scan.")
print("V38-U MeshJobCodec decodes sparse tint rows by set-bit iteration and dense rows by a single pass.")
print("V38-W MeshJobCodec validates tint mask counts during decode without a separate pre-count pass.")
print("V38-X SectionRenderDispatcher reuses one static ChunkSectionLayer values array in per-frame and per-section loops.")
print("V38-Y worker result installation iterates map keys and performs direct value lookup without Map.Entry wrappers.")
print("V38-V worker in-flight bookkeeping uses a primitive int-keyed fastutil map without boxed job IDs.")
print("V38-T worker region caches tint resolver identity rows and resets the cache at snapshot boundaries.")
print("V38-AP SectionSnapshotBuilder maintains tint-mask populations during marking and removes the four post-scan popcount passes.")
print("V38-AQ SectionSnapshotBuilder reuses grow-only sparse tint row buffers across the bounded scratch pool.")
print("V38-AR SectionSnapshotBuilder reuses its palette backing array and sends only the active ID prefix.")
print("V38-AS SectionSnapshotBuilder and CompileTask recycle bounded block-entity candidate buffers across async worker completion.")
print("V38-AS SectionSnapshotBuilder and CompileTask recycle bounded block-entity candidate buffers across async worker completion.")
print("V38-AT MeshJobCodec decodes sparse tint rows into compact values with byte-rank lookup and keeps dense rows directly indexed.")
print("V38-L snapshot builder trusts the prechecked fluidless section; per-cell fluid lookups removed.")
