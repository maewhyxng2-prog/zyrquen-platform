import { useEffect, useId, useRef } from 'react';

interface ZyrquenLogoProps {
  size?: number;
  className?: string;
  title?: string;
  animated?: boolean;
}

const INFINITY_PATH =
  'M62 92 C62 58 104 58 120 92 C136 126 178 126 178 92 C178 58 136 58 120 92 C104 126 62 126 62 92 Z';
const TAIL_PATH = 'M137 78 C154 78 160 64 150 54';

export function ZyrquenLogo({
  size = 48,
  className,
  title = 'ZYRQUEN',
  animated = true,
}: ZyrquenLogoProps) {
  const uid = useId().replace(/:/g, '');
  const gradientId = `zyrquen-infinity-${uid}`;
  const glowId = `zyrquen-glow-${uid}`;
  const svgRef = useRef(null) as { current: SVGSVGElement | null };

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return;
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const syncMotion = () => {
      const reduced =
        !animated ||
        media.matches ||
        document.documentElement.classList.contains('reduce-motion');
      if (reduced) {
        svg.pauseAnimations();
      } else {
        svg.unpauseAnimations();
      }
    };
    syncMotion();
    media.addEventListener('change', syncMotion);
    const observer = new MutationObserver(syncMotion);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['class'],
    });
    return () => {
      media.removeEventListener('change', syncMotion);
      observer.disconnect();
    };
  }, [animated]);


  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 240 160"
      role="img"
      aria-label={title}
      className={className}
      ref={svgRef}
    >
      <defs>
        <linearGradient id={gradientId} x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#A5F3FC" />
          <stop offset="35%" stopColor="#22D3EE" />
          <stop offset="70%" stopColor="#0EA5E9" />
          <stop offset="92%" stopColor="#2563EB" />
          <stop offset="100%" stopColor="#6366F1" />
        </linearGradient>
        <filter id={glowId} x="-40%" y="-40%" width="180%" height="180%">
          <feGaussianBlur stdDeviation="5" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <rect x="4" y="4" width="232" height="152" rx="34" fill="#030712" />
      <rect x="4" y="4" width="232" height="152" rx="34" fill="none" stroke="#164E63" strokeWidth="2" />

      <path
        d={INFINITY_PATH}
        fill="none"
        stroke={`url(#${gradientId})`}
        strokeWidth="15"
        strokeLinecap="round"
        strokeLinejoin="round"
        filter={`url(#${glowId})`}
      >
        {animated && (
          <animate attributeName="opacity" values="0.88;1;0.88" dur="2.4s" repeatCount="indefinite" />
        )}
      </path>
      <path
        d={INFINITY_PATH}
        fill="none"
        stroke="#ECFEFF"
        strokeWidth="4"
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity="0.9"
        pathLength={100}
        strokeDasharray="16 84"
      >
        {animated && (
          <animate attributeName="stroke-dashoffset" from="0" to="-100" dur="3s" repeatCount="indefinite" />
        )}
      </path>

      <g>
        {animated && (
          <animateTransform attributeName="transform" type="translate" values="0 0;0 -2;0 0" dur="3.6s" repeatCount="indefinite" />
        )}
        <g>
          {animated && (
            <animateTransform attributeName="transform" type="rotate" values="-3 137 78;5 137 78;-3 137 78" dur="2.8s" repeatCount="indefinite" />
          )}
          <path d={TAIL_PATH} fill="none" stroke="#020617" strokeWidth="9" strokeLinecap="round" />
          <path d={TAIL_PATH} fill="none" stroke="#67E8F9" strokeWidth="2" strokeLinecap="round" opacity="0.8" />
        </g>
        <path d="M103 82 C103 66 111 58 120 58 C129 58 137 66 137 82 C137 90 130 94 120 94 C110 94 103 90 103 82 Z" fill="#020617" stroke="#67E8F9" strokeWidth="2" />
        <path d="M105 42 L109 24 L119 36 L121 36 L131 24 L135 42 C129 36 111 36 105 42 Z" fill="#020617" stroke="#67E8F9" strokeWidth="2" strokeLinejoin="round" />
        <ellipse cx="120" cy="47" rx="17" ry="14" fill="#020617" stroke="#67E8F9" strokeWidth="2" />
        <ellipse cx="113" cy="47" rx="2.6" ry="4.2" fill="#22D3EE">
          {animated && (
            <animate attributeName="ry" values="4.2;4.2;0.4;4.2" keyTimes="0;0.92;0.96;1" dur="4.5s" repeatCount="indefinite" />
          )}
        </ellipse>
        <ellipse cx="127" cy="47" rx="2.6" ry="4.2" fill="#22D3EE">
          {animated && (
            <animate attributeName="ry" values="4.2;4.2;0.4;4.2" keyTimes="0;0.92;0.96;1" dur="4.5s" repeatCount="indefinite" />
          )}
        </ellipse>
        <path d="M117 54 L123 54 L120 57 Z" fill="#67E8F9" />
      </g>
    </svg>
  );
}
