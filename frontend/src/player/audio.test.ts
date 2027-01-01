import { describe, expect, it } from "vitest";
import { audioLabel } from "./audio";

describe("audioLabel", () => {
  it("names the language, including the codes Matroska uses", () => {
    expect(audioLabel({ index: 0, language: "eng", title: "" })).toBe("English");
    expect(audioLabel({ index: 1, language: "dut", title: "Commentary" })).toBe("Dutch – Commentary");
  });

  it("numbers a track that has no language or title", () => {
    expect(audioLabel({ index: 2, language: "und", title: "" })).toBe("Track 3");
  });
});
