package com.mojang.blaze3d.vertex;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.Arrays;

import org.lwjgl.system.MemoryUtil;

public final class MeshSortIndexWriterTest {
   private static void check(boolean condition, String message) {
      if (!condition) throw new AssertionError(message);
   }

   private static int[] expected(final int[] starts) {
      int[] out = new int[starts.length * 6];
      int p = 0;
      for (int start : starts) {
         int base = start * 4;
         out[p++] = base;
         out[p++] = base + 1;
         out[p++] = base + 2;
         out[p++] = base + 2;
         out[p++] = base + 3;
         out[p++] = base;
      }
      return out;
   }

   private static byte[] expectedBytes(final int[] values, final boolean intIndices) {
      int elementBytes = intIndices ? 4 : 2;
      ByteBuffer out = ByteBuffer.allocate(values.length * elementBytes).order(ByteOrder.LITTLE_ENDIAN);
      for (int value : values) {
         if (intIndices) out.putInt(value);
         else out.putShort((short)value);
      }
      return out.array();
   }

   private static void testBuffer(final int[] starts, final boolean intIndices) {
      int[] values = expected(starts);
      byte[] expectedBytes = expectedBytes(values, intIndices);
      ByteBuffer actual = ByteBuffer.allocate(expectedBytes.length).order(ByteOrder.LITTLE_ENDIAN);
      MeshSortIndexWriter.writeToBuffer(actual, starts, intIndices);
      check(Arrays.equals(actual.array(), expectedBytes),
         "ByteBuffer index bytes differ for intIndices=" + intIndices);
      check(actual.position() == expectedBytes.length, "ByteBuffer writer advances exactly one index stream");
   }

   private static void testNative(final int[] starts, final boolean intIndices) {
      int[] values = expected(starts);
      byte[] expectedBytes = expectedBytes(values, intIndices);
      byte[] actual = new byte[expectedBytes.length + 8];
      Arrays.fill(actual, (byte)0x5A);
      long start = MemoryUtil.register(actual);
      long end = MeshSortIndexWriter.writeToNative(start + 4L, starts, intIndices);
      check(end == start + 4L + expectedBytes.length,
         "native writer returns the exact next byte address");
      check(Arrays.equals(
            Arrays.copyOfRange(actual, 4, 4 + expectedBytes.length),
            expectedBytes),
         "native index bytes differ for intIndices=" + intIndices);
      check(actual[0] == (byte)0x5A && actual[3] == (byte)0x5A
            && actual[4 + expectedBytes.length] == (byte)0x5A,
         "native writer stays inside the reserved region");
   }

   public static void main(String[] args) {
      int[] starts = {0, 1, 2, 7, 15, 31, 127, 1024, 8191, 16383};
      testBuffer(starts, false);
      testBuffer(starts, true);
      testNative(starts, false);
      testNative(starts, true);
      testBuffer(new int[0], false);
      testNative(new int[0], true);
      System.out.println("MeshSortIndexWriterTest PASS quadStarts=" + starts.length
         + " shortAndInt=true nativeAndByteBuffer=true");
   }
}
