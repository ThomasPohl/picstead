/** Geometry of the full-screen view. Coordinates are relative to the center of the screen. */

export interface Size {
  width: number;
  height: number;
}

export interface Zoom {
  scale: number;
  x: number;
  y: number;
}

export const FITTED: Zoom = { scale: 1, x: 0, y: 0 };
export const MAX_SCALE = 6;

/** The largest frame with the proportions of the photo that fits on the screen. */
export function fit(photo: Size, screen: Size): Size {
  const factor = Math.min(screen.width / photo.width, screen.height / photo.height);
  return { width: photo.width * factor, height: photo.height * factor };
}

/** Limits a zoom so that no edge of the photo moves into the screen without need. */
export function clamp({ scale, x, y }: Zoom, frame: Size, screen: Size): Zoom {
  const limited = Math.min(MAX_SCALE, Math.max(1, scale));
  const right = Math.max(0, (frame.width * limited - screen.width) / 2);
  const bottom = Math.max(0, (frame.height * limited - screen.height) / 2);
  return {
    scale: limited,
    x: Math.min(right, Math.max(-right, x)),
    y: Math.min(bottom, Math.max(-bottom, y)),
  };
}

/** Changes the scale and moves the spot that was below `from` to `to`. */
export function zoomAt(
  zoom: Zoom,
  scale: number,
  from: { x: number; y: number },
  to: { x: number; y: number } = from,
): Zoom {
  const limited = Math.min(MAX_SCALE, Math.max(1, scale));
  const factor = limited / zoom.scale;
  return {
    scale: limited,
    x: to.x - (from.x - zoom.x) * factor,
    y: to.y - (from.y - zoom.y) * factor,
  };
}

/** Result of letting go: -1 previous, 0 stay, 1 next. Speed is in pixels per millisecond. */
export function swipeStep(distance: number, speed: number, width: number): -1 | 0 | 1 {
  const fast = Math.abs(speed) > 0.35 && Math.sign(speed) === Math.sign(distance);
  if (!fast && Math.abs(distance) < width * 0.4) return 0;
  return distance < 0 ? 1 : -1;
}
