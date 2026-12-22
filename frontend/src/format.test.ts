import { expect, test } from "vitest";
import { formatBytes, formatRuntime, formatTime } from "./format";

test("formats sizes, times and runtimes", () => {
  expect([0, 1536, 20 * 1024 ** 2, 1.5 * 1024 ** 4].map(formatBytes)).toEqual(["0 B", "1.5 KB", "20 MB", "1.5 TB"]);
  expect([-1, 65.9, 3661].map(formatTime)).toEqual(["0:00", "1:05", "1:01:01"]);
  expect([45, 125].map(formatRuntime)).toEqual(["45m", "2h 5m"]);
});
