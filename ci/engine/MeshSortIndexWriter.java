package com.mojang.blaze3d.vertex;

import java.nio.ByteBuffer;

import org.lwjgl.system.MemoryUtil;

/**
 * Primitive quad-index expansion without allocating a per-sort mutable-long cursor
 * or an IntConsumer lambda for each output index.
 */
public final class MeshSortIndexWriter {
   private MeshSortIndexWriter() {
   }

   public static void writeToBuffer(final ByteBuffer target, final int[] quadStarts,
         final boolean intIndices) {
      if (intIndices) {
         for (int quadStart : quadStarts) {
            int base = quadStart * 4;
            target.putInt(base);
            target.putInt(base + 1);
            target.putInt(base + 2);
            target.putInt(base + 2);
            target.putInt(base + 3);
            target.putInt(base);
         }
      } else {
         for (int quadStart : quadStarts) {
            int base = quadStart * 4;
            target.putShort((short)base);
            target.putShort((short)(base + 1));
            target.putShort((short)(base + 2));
            target.putShort((short)(base + 2));
            target.putShort((short)(base + 3));
            target.putShort((short)base);
         }
      }
   }

   public static long writeToNative(long pointer, final int[] quadStarts, final boolean intIndices) {
      if (intIndices) {
         for (int quadStart : quadStarts) {
            int base = quadStart * 4;
            MemoryUtil.memPutInt(pointer, base);
            pointer += 4L;
            MemoryUtil.memPutInt(pointer, base + 1);
            pointer += 4L;
            MemoryUtil.memPutInt(pointer, base + 2);
            pointer += 4L;
            MemoryUtil.memPutInt(pointer, base + 2);
            pointer += 4L;
            MemoryUtil.memPutInt(pointer, base + 3);
            pointer += 4L;
            MemoryUtil.memPutInt(pointer, base);
            pointer += 4L;
         }
      } else {
         for (int quadStart : quadStarts) {
            int base = quadStart * 4;
            MemoryUtil.memPutShort(pointer, (short)base);
            pointer += 2L;
            MemoryUtil.memPutShort(pointer, (short)(base + 1));
            pointer += 2L;
            MemoryUtil.memPutShort(pointer, (short)(base + 2));
            pointer += 2L;
            MemoryUtil.memPutShort(pointer, (short)(base + 2));
            pointer += 2L;
            MemoryUtil.memPutShort(pointer, (short)(base + 3));
            pointer += 2L;
            MemoryUtil.memPutShort(pointer, (short)base);
            pointer += 2L;
         }
      }
      return pointer;
   }
}
