package org.lwjgl.system;

/** Test-only native-memory stub for the exact writer helper. */
public final class MemoryUtil {
   private static byte[] memory;
   private static long base;

   private MemoryUtil() {
   }

   public static long register(final byte[] bytes) {
      memory = bytes;
      base = 0x10000L;
      return base;
   }

   public static void memPutShort(final long address, final short value) {
      int offset = offset(address, 2);
      memory[offset] = (byte)value;
      memory[offset + 1] = (byte)(value >>> 8);
   }

   public static void memPutInt(final long address, final int value) {
      int offset = offset(address, 4);
      memory[offset] = (byte)value;
      memory[offset + 1] = (byte)(value >>> 8);
      memory[offset + 2] = (byte)(value >>> 16);
      memory[offset + 3] = (byte)(value >>> 24);
   }

   private static int offset(final long address, final int width) {
      long offset = address - base;
      if (memory == null || offset < 0L || offset + width > memory.length) {
         throw new IndexOutOfBoundsException("native write outside test buffer");
      }
      return (int)offset;
   }
}
