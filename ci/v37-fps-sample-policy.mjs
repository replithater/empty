export const DEFAULT_MAX_VALID_FRAME_MS = 30000;

export function collectValidFrameIntervals(frames, maxFrameMs = DEFAULT_MAX_VALID_FRAME_MS) {
  if (!Number.isFinite(maxFrameMs) || maxFrameMs <= 0.1) {
    throw new RangeError('maxFrameMs must be finite and greater than 0.1 ms');
  }
  if (!Array.isArray(frames)) {
    throw new TypeError('frames must be an array of frame intervals');
  }
  return frames.filter(frameMs =>
    Number.isFinite(frameMs) && frameMs > 0.1 && frameMs <= maxFrameMs);
}
