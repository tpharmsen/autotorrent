import type { AudioTrack } from "../api/client";

const STORAGE_KEY = "audio-language";

export function preferredAudioLanguage(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // Storage can be blocked.
  }
}

export function rememberAudioLanguage(language: string): void {
  if (language === "und") return; // Says nothing about what to pick elsewhere.
  try {
    localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // The choice then only lasts while this player is open.
  }
}

function languageName(code: string): string | null {
  if (code === "und") return null;
  try {
    return new Intl.DisplayNames(["en"], { type: "language" }).of(code) ?? code;
  } catch {
    return code; // Not a valid language code.
  }
}

export function audioLabel({ index, language, title }: AudioTrack): string {
  const name = [languageName(language), title].filter(Boolean).join(" – ");
  return name || `Track ${index + 1}`;
}
