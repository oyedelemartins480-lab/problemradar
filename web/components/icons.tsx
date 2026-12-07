type P = { className?: string };
const s = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

export const RadarMark = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <circle cx="12" cy="12" r="9" opacity=".35" />
    <circle cx="12" cy="12" r="5" opacity=".6" />
    <path d="M12 12 19 6" />
    <circle cx="16.5" cy="8.5" r="1.6" fill="currentColor" stroke="none" />
  </svg>
);
export const IconBoard = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <rect x="3" y="4" width="18" height="5" rx="1.5" /><rect x="3" y="11" width="18" height="5" rx="1.5" /><path d="M3 20h12" />
  </svg>
);
export const IconGraph = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <circle cx="6" cy="7" r="2.5" /><circle cx="18" cy="6" r="2.5" /><circle cx="12" cy="17" r="2.5" /><path d="m8.3 8.2 2.6 6.6M15.8 7.6l-2.6 7.2M8.5 6.7 15.5 6.2" />
  </svg>
);
export const IconSources = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <path d="M5 19a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z" /><path d="M4 11a9 9 0 0 1 9 9M4 4a16 16 0 0 1 16 16" />
  </svg>
);
export const IconEvals = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />
  </svg>
);
export const IconSearch = ({ className }: P) => (
  <svg viewBox="0 0 24 24" className={className} aria-hidden="true" {...s}>
    <circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" />
  </svg>
);
export const IconArrowLeft = ({ className }: P) => (
  <svg viewBox="0 0 24 24" width="18" height="18" className={className} aria-hidden="true" {...s}>
    <path d="M19 12H5M11 18l-6-6 6-6" />
  </svg>
);
export const IconExternal = ({ className }: P) => (
  <svg viewBox="0 0 24 24" width="14" height="14" className={className} aria-hidden="true" {...s}>
    <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />
  </svg>
);
