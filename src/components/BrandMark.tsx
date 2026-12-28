interface BrandMarkProps {
  collapsed?: boolean;
}

export function BrandMark({ collapsed = false }: BrandMarkProps) {
  return (
    <div className="flex items-center gap-3 min-w-0">
      <div
        className="w-8 h-8 rounded-lg bg-[#131e30] border border-[#7aa7d9]/25 flex items-center justify-center shrink-0"
        aria-hidden="true"
      >
        <svg viewBox="0 0 24 24" className="w-[18px] h-[18px]" fill="none">
          <path
            d="M4.5 6.5H19.5L9.5 17.5H19.5"
            stroke="#7aa7d9"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d="M4.5 17.5H7.2"
            stroke="#edf2f7"
            strokeWidth="2"
            strokeLinecap="round"
          />
        </svg>
      </div>
      {!collapsed && (
        <span
          className="text-[16px] font-bold tracking-[0.08em] text-[#edf2f7] whitespace-nowrap shrink-0"
          style={{ fontFamily: 'var(--font-display)' }}
        >
          ZYRQUEN
        </span>
      )}
    </div>
  );
}
