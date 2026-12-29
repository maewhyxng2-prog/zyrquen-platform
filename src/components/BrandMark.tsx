interface BrandMarkProps {
  collapsed?: boolean;
  subtitle?: string;
}

export function BrandMark({
  collapsed = false,
  subtitle = 'Agent Platform',
}: BrandMarkProps) {
  return (
    <div className="flex items-center gap-3 min-w-0">
      <div
        className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#8b5cf6] via-[#6d4aff] to-[#2563eb] flex items-center justify-center shrink-0 border border-white/15 shadow-[0_0_20px_rgba(109,74,255,0.35)]"
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" className="w-5 h-5 text-white" fill="none">
          <path
            d="M5.5 6.5H18.5L6.5 17.5H18.5"
            stroke="currentColor"
            strokeWidth="2.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
      {!collapsed && (
        <div className="min-w-0 text-left">
          <p
            className="text-[17px] leading-tight font-bold tracking-[0.06em] text-white whitespace-nowrap"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            ZYRQUEN
          </p>
          <p className="text-[11px] leading-tight text-[#8f9bc2] whitespace-nowrap mt-0.5">
            {subtitle}
          </p>
        </div>
      )}
    </div>
  );
}
