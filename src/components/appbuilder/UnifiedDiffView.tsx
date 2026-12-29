interface UnifiedDiffViewProps {
  diff: string;
  maxHeightClass?: string;
}

export function UnifiedDiffView({
  diff,
  maxHeightClass = 'max-h-56',
}: UnifiedDiffViewProps) {
  const lines = diff.replace(/\r\n/g, '\n').split('\n');

  return (
    <div
      className={`overflow-auto ${maxHeightClass} bg-[#050812] text-[10.5px] leading-relaxed`}
      style={{ fontFamily: 'var(--font-mono)' }}
    >
      {lines.map((line, idx) => {
        let cls = 'text-[#cbd5e1] px-2.5';
        if (line.startsWith('+++') || line.startsWith('---')) {
          cls = 'text-violet-300 bg-violet-950/25 px-2.5 font-semibold';
        } else if (line.startsWith('@@')) {
          cls = 'text-sky-300 bg-sky-950/25 px-2.5';
        } else if (line.startsWith('+')) {
          cls = 'text-emerald-200 bg-emerald-950/40 px-2.5';
        } else if (line.startsWith('-')) {
          cls = 'text-red-200 bg-red-950/40 px-2.5';
        }
        return (
          <div key={idx} className={`whitespace-pre ${cls}`}>
            {line === '' ? ' ' : line}
          </div>
        );
      })}
    </div>
  );
}
