/** Arrow-key focus movement, so the app works with a TV remote. */

const FOCUSABLE = "a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled)";
const DIRECTIONS = {
  ArrowLeft: [-1, 0],
  ArrowRight: [1, 0],
  ArrowUp: [0, -1],
  ArrowDown: [0, 1],
} as const;

type Direction = keyof typeof DIRECTIONS;
type Box = Pick<DOMRect, "left" | "right" | "top" | "bottom">;

const isDirection = (key: string): key is Direction => key in DIRECTIONS;
const gap = (a1: number, a2: number, b1: number, b2: number) => Math.max(0, b1 - a2, a1 - b2);

/** Lower is better; null when `to` is not in that direction. */
export function score(from: Box, to: Box, direction: Direction): number | null {
  const [dx, dy] = DIRECTIONS[direction];
  const x = (to.left + to.right - from.left - from.right) / 2;
  const y = (to.top + to.bottom - from.top - from.bottom) / 2;
  const forward = x * dx + y * dy;
  if (forward <= 1) return null;
  const sideways = dx
    ? gap(from.top, from.bottom, to.top, to.bottom)
    : gap(from.left, from.right, to.left, to.right);
  // Left and right stay within a row instead of jumping to another one.
  if (dx && sideways > 0) return null;
  return forward + sideways * 3 + Math.abs(dx ? y : x) * 0.1;
}

/** Controls that use the arrow keys themselves keep them. */
function ownsKey(element: Element, key: Direction): boolean {
  const horizontal = key === "ArrowLeft" || key === "ArrowRight";
  if (element instanceof HTMLSelectElement) return !horizontal;
  if (element instanceof HTMLInputElement) {
    return element.getAttribute("aria-orientation") === "vertical" ? !horizontal : horizontal;
  }
  return false;
}

export function handleArrowKey(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
  if (!isDirection(event.key)) return;
  const current = document.activeElement;
  if (!(current instanceof HTMLElement) || current === document.body) {
    const first = document.querySelector<HTMLElement>(`main :is(${FOCUSABLE})`);
    if (!first) return;
    event.preventDefault();
    first.focus();
    return;
  }
  if (ownsKey(current, event.key)) return;

  const from = current.getBoundingClientRect();
  let best: HTMLElement | null = null;
  let bestScore = Infinity;
  for (const element of document.querySelectorAll<HTMLElement>(FOCUSABLE)) {
    const box = element.getBoundingClientRect();
    if (element === current || !box.width || !box.height) continue;
    const value = score(from, box, event.key);
    if (value !== null && value < bestScore) {
      best = element;
      bestScore = value;
    }
  }
  if (!best) return;
  event.preventDefault();
  best.focus({ preventScroll: true });
  best.scrollIntoView({ block: "center", inline: "center", behavior: "smooth" });
}
