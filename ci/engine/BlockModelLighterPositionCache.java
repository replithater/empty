package net.minecraft.client.renderer.block;

import java.util.Arrays;

/**
 * Thread-confined bounded cache for the two position-based values used by
 * BlockModelLighter. It preserves independent FIFO windows for packed light
 * and shade brightness while storing both values in one primitive key table.
 */
final class BlockModelLighterPositionCache {
    static final int MISSING_PACKED_BRIGHTNESS = Integer.MIN_VALUE;
    static final float MISSING_SHADE_BRIGHTNESS = Float.NaN;

    private static final int VALUES_PER_KIND = 100;
    private static final int TABLE_CAPACITY = 512;
    private static final int TABLE_MASK = TABLE_CAPACITY - 1;
    private static final byte OCCUPIED = 1;
    private static final byte DELETED = 2;
    private static final byte PACKED_PRESENT = 1;
    private static final byte SHADE_PRESENT = 2;

    private final long[] keys = new long[TABLE_CAPACITY];
    private final int[] packedBrightness = new int[TABLE_CAPACITY];
    private final float[] shadeBrightness = new float[TABLE_CAPACITY];
    private final byte[] flags = new byte[TABLE_CAPACITY];
    private final byte[] states = new byte[TABLE_CAPACITY];

    private final long[] packedOrder = new long[VALUES_PER_KIND];
    private final long[] shadeOrder = new long[VALUES_PER_KIND];
    private int packedSize;
    private int packedCursor;
    private int shadeSize;
    private int shadeCursor;

    int getPackedBrightness(final long key) {
        final int slot = findExisting(key);
        return slot >= 0 && (this.flags[slot] & PACKED_PRESENT) != 0
                ? this.packedBrightness[slot] : MISSING_PACKED_BRIGHTNESS;
    }

    void putPackedBrightness(final long key, final int value) {
        final int slot = findOrInsert(key);
        if ((this.flags[slot] & PACKED_PRESENT) == 0) {
            if (this.packedSize == VALUES_PER_KIND) {
                clearFlag(this.packedOrder[this.packedCursor], PACKED_PRESENT);
            } else {
                ++this.packedSize;
            }
            this.packedOrder[this.packedCursor] = key;
            this.packedCursor = (this.packedCursor + 1) % VALUES_PER_KIND;
            this.flags[slot] |= PACKED_PRESENT;
        }
        this.packedBrightness[slot] = value;
    }

    float getShadeBrightness(final long key) {
        final int slot = findExisting(key);
        return slot >= 0 && (this.flags[slot] & SHADE_PRESENT) != 0
                ? this.shadeBrightness[slot] : MISSING_SHADE_BRIGHTNESS;
    }

    void putShadeBrightness(final long key, final float value) {
        final int slot = findOrInsert(key);
        if ((this.flags[slot] & SHADE_PRESENT) == 0) {
            if (this.shadeSize == VALUES_PER_KIND) {
                clearFlag(this.shadeOrder[this.shadeCursor], SHADE_PRESENT);
            } else {
                ++this.shadeSize;
            }
            this.shadeOrder[this.shadeCursor] = key;
            this.shadeCursor = (this.shadeCursor + 1) % VALUES_PER_KIND;
            this.flags[slot] |= SHADE_PRESENT;
        }
        this.shadeBrightness[slot] = value;
    }

    void clear() {
        Arrays.fill(this.states, (byte) 0);
        this.packedSize = 0;
        this.packedCursor = 0;
        this.shadeSize = 0;
        this.shadeCursor = 0;
    }

    int packedSize() {
        return this.packedSize;
    }

    int shadeSize() {
        return this.shadeSize;
    }

    int occupiedKeyCount() {
        int count = 0;
        for (byte state : this.states) {
            if (state == OCCUPIED) {
                ++count;
            }
        }
        return count;
    }

    static int initialSlot(final long key) {
        long hash = key;
        hash ^= hash >>> 33;
        hash *= 0xff51afd7ed558ccdL;
        hash ^= hash >>> 33;
        hash *= 0xc4ceb9fe1a85ec53L;
        hash ^= hash >>> 33;
        return ((int) hash) & TABLE_MASK;
    }

    private int findExisting(final long key) {
        int slot = initialSlot(key);
        for (int probes = 0; probes < TABLE_CAPACITY; ++probes) {
            final byte state = this.states[slot];
            if (state == 0) {
                return -1;
            }
            if (state == OCCUPIED && this.keys[slot] == key) {
                return slot;
            }
            slot = (slot + 1) & TABLE_MASK;
        }
        return -1;
    }

    private int findOrInsert(final long key) {
        int slot = initialSlot(key);
        int firstDeleted = -1;
        for (int probes = 0; probes < TABLE_CAPACITY; ++probes) {
            final byte state = this.states[slot];
            if (state == 0) {
                return firstDeleted >= 0 ? occupy(firstDeleted, key) : occupy(slot, key);
            }
            if (state == DELETED) {
                if (firstDeleted < 0) {
                    firstDeleted = slot;
                }
            } else if (this.keys[slot] == key) {
                return slot;
            }
            slot = (slot + 1) & TABLE_MASK;
        }
        if (firstDeleted >= 0) {
            return occupy(firstDeleted, key);
        }
        throw new IllegalStateException("BlockModelLighter position cache is full");
    }

    private int occupy(final int slot, final long key) {
        this.states[slot] = OCCUPIED;
        this.keys[slot] = key;
        this.flags[slot] = 0;
        return slot;
    }

    private void clearFlag(final long key, final byte flag) {
        final int slot = findExisting(key);
        if (slot < 0 || (this.flags[slot] & flag) == 0) {
            throw new IllegalStateException("BlockModelLighter FIFO cache order is inconsistent");
        }
        this.flags[slot] &= (byte) ~flag;
        if (this.flags[slot] == 0) {
            this.states[slot] = DELETED;
        }
    }
}
