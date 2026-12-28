import { expect, test } from "vitest";
import { score } from "./spatialNavigation";

const box = (left: number, top: number) => ({ left, top, right: left + 10, bottom: top + 10 });

test("only considers elements in the pressed direction", () => {
  expect(score(box(0, 0), box(20, 0), "ArrowRight")).not.toBeNull();
  expect(score(box(0, 0), box(20, 0), "ArrowLeft")).toBeNull();
  expect(score(box(0, 0), box(20, 0), "ArrowDown")).toBeNull();
});

test("moves within a row sideways and prefers the aligned element vertically", () => {
  expect(score(box(0, 0), box(20, 50), "ArrowRight")).toBeNull();
  const aligned = score(box(0, 0), box(0, 40), "ArrowDown") ?? Infinity;
  const diagonal = score(box(0, 0), box(60, 40), "ArrowDown") ?? Infinity;
  expect(aligned).toBeLessThan(diagonal);
});
