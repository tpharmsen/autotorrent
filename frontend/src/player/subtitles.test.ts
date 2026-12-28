import { expect, test } from "vitest";
import { parseVtt } from "./subtitles";

test("parses short and long timestamps and multi-line text", () => {
  const vtt = "WEBVTT\n\n00:01.500 --> 00:02.000\nOne\nTwo\n\n01:00:00.000 --> 01:00:01.000 align:start\nLate\n\n00:05.000 -->";
  expect(parseVtt(vtt)).toEqual([
    { start: 1.5, end: 2, text: "One\nTwo" },
    { start: 3600, end: 3601, text: "Late" },
  ]);
});
