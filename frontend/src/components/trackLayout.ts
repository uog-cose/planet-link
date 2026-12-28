import { useCallback, useEffect, useState } from "react";
import type { RefCallback } from "react";

export type TrackStopBase = { threshold: number };

export type TrackLayout<T extends TrackStopBase> = {
  stops: Array<T & { bottom: number }>;
  usableHeight: number;
  trackHeight: number;
  minGap: number;
};

/** Measure an element so track spacing can adapt to its real viewport. */
export function useElementSize<T extends HTMLElement>(): [
  RefCallback<T>,
  { width: number; height: number },
] {
  const [node, setNode] = useState<T | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const ref = useCallback((element: T | null) => setNode(element), []);

  useEffect(() => {
    if (!node) return;
    const measure = () => {
      const width = node.clientWidth;
      const height = node.clientHeight;
      setSize((previous) =>
        previous.width === width && previous.height === height
          ? previous
          : { width, height },
      );
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [node]);

  return [ref, size];
}

/** Uniform minimum gap between any two consecutive stops, in pixels. */
const MIN_GAP = 60;

/**
 * Lay out stops using two components:
 *
 * 1. A fixed minimum of `MIN_GAP` (60px) per interval, for every stop
 *    regardless of type (milestone or rung), so nothing can ever feel cramped.
 * 2. A percentage-based share of the viewport's usable height, distributed
 *    across intervals in proportion to each interval's XP delta over the
 *    overall maximum XP.
 *
 * The track therefore grows by `MIN_GAP` per configured stop (milestones +
 * rungs), which also means the scrollable area scales with the number of
 * stops rather than hardcoding pixel offsets per stop type.
 */
export function layoutTrackStops<T extends TrackStopBase>(
  input: readonly T[],
  {
    viewportHeight,
    top,
    bottom,
    fallbackViewportHeight = 410,
  }: {
    viewportHeight: number;
    viewportWidth: number;
    top: number;
    bottom: number;
    fallbackViewportHeight?: number;
  },
): TrackLayout<T> {
  const measuredHeight =
    viewportHeight > 0 ? viewportHeight : fallbackViewportHeight;
  const viewportUsable = Math.max(measuredHeight - top - bottom, 0);

  if (!input.length) {
    return { stops: [], usableHeight: 0, trackHeight: top + bottom, minGap: 0 };
  }

  const maxThreshold = Math.max(...input.map((stop) => stop.threshold)) || 1;
  const minimumTotal = input.length * MIN_GAP;

  // Total usable height = one viewport-height's worth of percentage-based
  // spacing + 60px of breathing room for each stop.
  const usableHeight = viewportUsable + minimumTotal;

  // Position each stop bottom-up. Each interval gets MIN_GAP plus a share of
  // the viewport-based height proportional to its percentage of total XP.
  let cursor = 0;
  const positions: number[] = [];
  for (let i = 0; i < input.length; i += 1) {
    const threshold = Math.max(0, input[i].threshold);
    const previousThreshold = i > 0 ? Math.max(0, input[i - 1].threshold) : 0;
    const deltaXp = Math.max(0, threshold - previousThreshold);
    const xpPercent = maxThreshold > 0 ? deltaXp / maxThreshold : 0;
    cursor += MIN_GAP + viewportUsable * xpPercent;
    positions.push(cursor);
  }

  const trackHeight = top + usableHeight + bottom;

  return {
    stops: input.map((stop, index) => ({
      ...stop,
      bottom: bottom + positions[index],
    })),
    usableHeight,
    trackHeight,
    minGap: MIN_GAP,
  };
}
