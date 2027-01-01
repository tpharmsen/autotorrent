import { type RefObject, useEffect, useRef, useState } from "react";
import { Icon } from "../components/Icon";

const STORAGE_KEY = "volume";

function savedVolume(): number {
  try {
    const value = Number(localStorage.getItem(STORAGE_KEY) ?? 1);
    return value >= 0 && value <= 1 ? value : 1;
  } catch {
    return 1; // Storage can be blocked.
  }
}

/** The speaker button and the slider that drops up from it. */
export function Volume({ videoRef }: { videoRef: RefObject<HTMLVideoElement | null> }) {
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [volume, setVolume] = useState(savedVolume);
  const [muted, setMuted] = useState(false);
  const silent = muted || volume === 0;
  const level = silent ? 0 : Math.round(volume * 100);

  useEffect(() => {
    const element = videoRef.current;
    if (!element) return;
    element.volume = volume;
    element.muted = muted;
  }, [videoRef, volume, muted]);

  // Close when the user clicks or moves the focus elsewhere.
  useEffect(() => {
    if (!open) return;
    const closeOutside = (event: Event) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("focusin", closeOutside);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("focusin", closeOutside);
    };
  }, [open]);

  const change = (value: number) => {
    setVolume(value);
    setMuted(false);
    try {
      localStorage.setItem(STORAGE_KEY, String(value));
    } catch {
      // The volume then only lasts while this player is open.
    }
  };

  return (
    <div
      className="volume"
      ref={root}
      onKeyDown={(event) => {
        if (event.key !== "Escape" || !open) return;
        setOpen(false);
        toggle.current?.focus();
      }}
    >
      <button type="button" ref={toggle} onClick={() => setOpen(!open)} aria-label="Volume" aria-expanded={open}>
        <Icon name={silent ? "muted" : "volume"} />
      </button>
      {open && (
        <div className="volume-panel">
          <span>{level}%</span>
          <input
            type="range"
            aria-label="Volume level"
            aria-orientation="vertical"
            autoFocus
            min={0}
            max={100}
            step={5}
            value={level}
            style={{ background: `linear-gradient(to top, var(--accent) ${level}%, var(--track) 0)` }}
            onChange={(event) => change(Number(event.target.value) / 100)}
          />
          <button
            type="button"
            aria-label={silent ? "Unmute" : "Mute"}
            onClick={() => {
              if (volume === 0) change(1);
              else setMuted(!muted);
            }}
          >
            <Icon name={silent ? "muted" : "volume"} />
          </button>
        </div>
      )}
    </div>
  );
}
