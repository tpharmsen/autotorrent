const PATHS = {
  home: "M4 11l8-7 8 7v9h-5v-6H9v6H4z",
  search: "M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5L21 21",
  library: "M4 5v14M9 5v14M14 5l5 14",
  logout: "M14 4h5v16h-5M3 12h11M10 8l4 4-4 4",
  play: "M7 4v16l13-8z",
  pause: "M8 5v14M16 5v14",
  back: "M15 5l-7 7 7 7",
  volume: "M4 9v6h4l5 4V5L8 9zM17 9a4 4 0 0 1 0 6",
  muted: "M4 9v6h4l5 4V5L8 9zM17 9l4 6M21 9l-4 6",
  fullscreen: "M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5",
} as const;

export function Icon({ name }: { name: keyof typeof PATHS }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
