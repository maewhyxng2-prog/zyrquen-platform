interface ZyrquenEmblemProps {
  size?: number;
  className?: string;
  animated?: boolean;
  active?: boolean;
}

export function ZyrquenEmblem({
  size = 24,
  className = '',
  animated = false,
  active = false,
}: ZyrquenEmblemProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 28 28"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`zyrq-emblem-root ${active ? 'zyrq-emblem-active' : ''} ${className}`.trim()}
      data-animated={animated ? 'true' : 'false'}
      data-processing={active ? 'true' : 'false'}
      aria-hidden="true"
    >
      <rect
        x="2"
        y="2"
        width="24"
        height="24"
        rx="6"
        stroke="var(--zyrquen-cyan, #38BDF8)"
        strokeOpacity={active ? '0.75' : '0.45'}
        strokeWidth="1.25"
      />
      <path
        d="M8.5 8.75H19.5L8.5 19.25H19.5"
        stroke="var(--zyrquen-silver-blue, #D8E8FA)"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

interface ZyrquenInfinityMarkProps {
  size?: number;
  className?: string;
  glow?: boolean;
  pedestal?: boolean;
}

export function ZyrquenInfinityMark({
  size = 32,
  className = '',
}: ZyrquenInfinityMarkProps) {
  return <ZyrquenEmblem size={size} className={className} animated={false} active={false} />;
}
