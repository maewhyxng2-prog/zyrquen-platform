import { ZyrquenLogo } from './brand/ZyrquenLogo';

interface BrandMarkProps {
  collapsed?: boolean;
  animated?: boolean;
}

export function BrandMark({ collapsed = false, animated = true }: BrandMarkProps) {
  return (
    <div className="flex items-center gap-3 min-w-0">
      <ZyrquenLogo
        size={44}
        className="w-11 h-8 shrink-0"
        title="ZYRQUEN logo"
        animated={animated}
      />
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
