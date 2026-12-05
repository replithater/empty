#!/usr/bin/env python3
"""Exercise the zero-copy ByteBuffer handoff semantics used for worker mesh results."""

from pathlib import Path
import subprocess
import tempfile

JAVA_SOURCE = r"""
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

public final class ExternalMeshByteViewTest {
    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static ByteBuffer incomingView(byte[] source, int offset, int length) {
        return ByteBuffer.wrap(source, offset, length).order(ByteOrder.nativeOrder());
    }

    public static void main(String[] args) {
        byte[] source = new byte[] { 11, 22, 33, 44, 55, 66, 77, 88, 99 };
        ByteBuffer incoming = incomingView(source, 2, 5);
        check(incoming.position() == 2, "wrapped view must retain the requested source offset");
        check(incoming.limit() == 7, "wrapped view must cap the source limit at offset + length");
        check(incoming.remaining() == 5, "wrapped view must expose only the requested bytes");
        check(incoming.order() == ByteOrder.nativeOrder(), "view must preserve native byte order");

        // This is the single slice performed by ByteBufferBuilder.Result(byteBuffer).
        ByteBuffer retained = incoming.slice().order(incoming.order());
        check(retained.position() == 0 && retained.limit() == 5 && retained.capacity() == 5,
            "the Result-owned slice must be tightly bounded");
        for (int i = 0; i < 5; ++i) {
            check(retained.get(i) == source[i + 2], "the retained view must begin at the requested offset");
        }

        retained.put(0, (byte) 123);
        check(source[2] == (byte) 123, "retained mesh data must share the transferred backing array");
        check(source[1] == 22 && source[7] == 88, "bytes outside the mesh range must remain untouched");

        ByteBuffer empty = incomingView(source, 4, 0);
        ByteBuffer emptyRetained = empty.slice().order(empty.order());
        check(empty.remaining() == 0 && emptyRetained.remaining() == 0,
            "empty mesh layers must retain an empty view");

        boolean invalidRangeRejected = false;
        try {
            incomingView(source, source.length - 1, 2);
        } catch (IndexOutOfBoundsException expected) {
            invalidRangeRejected = true;
        }
        check(invalidRangeRejected, "ByteBuffer.wrap must reject an invalid range");

        System.out.println("ExternalMeshByteViewTest PASS rangeSemantics=true sharedBacking=true singleSliceHandoff=true");
    }
}
"""

with tempfile.TemporaryDirectory(prefix="external-mesh-byte-view-") as temp_dir:
    source = Path(temp_dir) / "ExternalMeshByteViewTest.java"
    source.write_text(JAVA_SOURCE)
    subprocess.run(
        ["javac", "-Xlint:all", "-Werror", "-d", temp_dir, str(source)],
        check=True,
    )
    subprocess.run(
        ["java", "-cp", temp_dir, "ExternalMeshByteViewTest"],
        check=True,
    )
