import { useMemo, useState } from 'react';
import { Calculator, Copy, FileCode2, FileSpreadsheet } from 'lucide-react';
import { getTextStats, parseCsvRows } from '../utils/formatters';

interface ToolsViewProps {
  onNotify: (message: string) => void;
  onLogToolUse: (title: string, detail: string) => void;
}

const SAMPLE_JSON = `{
  "workspace": "ZYRQUEN",
  "mode": "Local Workspace",
  "modules": ["projects", "workspace", "resources", "tools"]
}`;

const SAMPLE_CSV = `รายการ,หมวดหมู่,จำนวน,หน่วย
ออกแบบหน้าจอ,Design,12,ชั่วโมง
พัฒนาโครงสร้าง,Frontend,20,ชั่วโมง
ตรวจสอบคุณภาพ,QA,8,ชั่วโมง`;

export function ToolsView({ onNotify, onLogToolUse }: ToolsViewProps) {
  const [activeTool, setActiveTool] = useState<'json' | 'csv' | 'calc'>('json');

  // JSON tool state
  const [jsonInput, setJsonInput] = useState(SAMPLE_JSON);
  const jsonResult = useMemo(() => {
    try {
      const parsed = JSON.parse(jsonInput);
      return {
        valid: true,
        formatted: JSON.stringify(parsed, null, 2),
        error: '',
      };
    } catch (err) {
      return {
        valid: false,
        formatted: '',
        error: err instanceof Error ? err.message : 'รูปแบบ JSON ไม่ถูกต้อง',
      };
    }
  }, [jsonInput]);

  // CSV tool state
  const [csvInput, setCsvInput] = useState(SAMPLE_CSV);
  const csvData = useMemo(() => parseCsvRows(csvInput), [csvInput]);

  // Margin / Budget Calculator state
  const [revenue, setRevenue] = useState('50000');
  const [cost, setCost] = useState('32500');
  const [feePercent, setFeePercent] = useState('7');

  const calc = useMemo(() => {
    const rev = Number.parseFloat(revenue) || 0;
    const c = Number.parseFloat(cost) || 0;
    const fee = rev * ((Number.parseFloat(feePercent) || 0) / 100);
    const net = rev - c - fee;
    const margin = rev > 0 ? (net / rev) * 100 : 0;
    return { rev, c, fee, net, margin };
  }, [revenue, cost, feePercent]);

  const jsonStats = useMemo(() => getTextStats(jsonInput), [jsonInput]);

  const handleFormatJson = () => {
    if (!jsonResult.valid) return;
    setJsonInput(jsonResult.formatted);
    onLogToolUse('จัดรูปแบบ JSON', `ตรวจสอบและจัดรูปแบบสำเร็จ (${jsonStats.lines} บรรทัด)`);
    onNotify('จัดรูปแบบ JSON เรียบร้อยแล้ว');
  };

  const handleCopyJson = async () => {
    try {
      await navigator.clipboard.writeText(jsonResult.valid ? jsonResult.formatted : jsonInput);
      onNotify('คัดลอกข้อความ JSON แล้ว');
    } catch {
      onNotify('ไม่สามารถคัดลอกอัตโนมัติได้');
    }
  };

  return (
    <div className="max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="pb-5 border-b border-[rgba(148,163,184,0.12)] space-y-1">
        <h1
          className="text-2xl font-semibold text-[#edf2f7]"
          style={{ fontFamily: 'var(--font-display)' }}
        >
          เครื่องมือ
        </h1>
        <p className="text-sm text-[#8796a9]">
          เครื่องมือช่วยงานพื้นฐานที่ทำงานบนเบราว์เซอร์ทั้งหมด (Client-side Utilities)
        </p>
      </div>

      {/* Tool Selector */}
      <div className="flex flex-wrap items-center gap-2">
        {(
          [
            { key: 'json', label: 'JSON Formatter & Validator', icon: FileCode2 },
            { key: 'csv', label: 'CSV Column Inspector', icon: FileSpreadsheet },
            { key: 'calc', label: 'เครื่องคำนวณต้นทุนและส่วนต่าง', icon: Calculator },
          ] as const
        ).map((tool) => {
          const Icon = tool.icon;
          const isActive = activeTool === tool.key;
          return (
            <button
              key={tool.key}
              type="button"
              onClick={() => setActiveTool(tool.key)}
              className={`inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium border transition-colors cursor-pointer whitespace-nowrap ${
                isActive
                  ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border-[#7aa7d9]/30'
                  : 'bg-[#0e1522] text-[#9aa7b8] border-[rgba(148,163,184,0.14)] hover:text-[#edf2f7] hover:bg-[#131c2c]'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{tool.label}</span>
            </button>
          );
        })}
      </div>

      {activeTool === 'json' && (
        <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-[#edf2f7]">
                JSON Formatter & Validator
              </h2>
              <p
                className={`text-xs mt-0.5 ${
                  jsonResult.valid ? 'text-[#64b891]' : 'text-[#d97373]'
                }`}
              >
                {jsonResult.valid
                  ? `โครงสร้างถูกต้อง · ${jsonStats.characters} ตัวอักษร`
                  : `ข้อผิดพลาด: ${jsonResult.error}`}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleCopyJson}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#131c2c] hover:bg-[#1a2538] text-xs font-medium text-[#edf2f7] cursor-pointer"
              >
                <Copy className="w-3.5 h-3.5" />
                <span>คัดลอก</span>
              </button>
              <button
                type="button"
                onClick={handleFormatJson}
                disabled={!jsonResult.valid}
                className="px-3.5 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] disabled:opacity-40 disabled:cursor-not-allowed text-[#07101c] text-xs font-semibold cursor-pointer"
              >
                จัดรูปแบบอัตโนมัติ
              </button>
            </div>
          </div>

          <textarea
            value={jsonInput}
            onChange={(e) => setJsonInput(e.target.value)}
            aria-label="ข้อมูล JSON"
            rows={12}
            className="w-full p-4 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-xs sm:text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none resize-y"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
        </section>
      )}

      {activeTool === 'csv' && (
        <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-[#edf2f7]">CSV Column Inspector</h2>
              <p className="text-xs text-[#8796a9] mt-0.5 tabular-nums">
                ตรวจพบ {csvData.headers.length} คอลัมน์ · {csvData.rows.length} แถวข้อมูล
              </p>
            </div>
          </div>

          <textarea
            value={csvInput}
            onChange={(e) => setCsvInput(e.target.value)}
            aria-label="ข้อมูล CSV"
            rows={6}
            className="w-full p-4 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-xs sm:text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none resize-y"
            style={{ fontFamily: 'var(--font-mono)' }}
          />

          <div className="rounded-lg border border-[rgba(148,163,184,0.14)] overflow-x-auto bg-[#080d16]">
            {csvData.headers.length === 0 ? (
              <p className="p-6 text-center text-xs text-[#8796a9]">
                วางข้อมูลรูปแบบ CSV เพื่อแสดงผลเป็นตาราง
              </p>
            ) : (
              <table className="w-full text-left border-collapse text-xs min-w-[480px]">
                <thead>
                  <tr className="border-b border-[rgba(148,163,184,0.14)] text-[#9aa7b8]">
                    {csvData.headers.map((header, idx) => (
                      <th key={`${header}-${idx}`} className="py-2.5 px-3 font-medium">
                        {header}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,163,184,0.08)]">
                  {csvData.rows.map((row, rowIdx) => (
                    <tr key={rowIdx}>
                      {row.map((cell, cellIdx) => (
                        <td key={cellIdx} className="py-2.5 px-3 text-[#cbd5e1] tabular-nums">
                          {cell}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </section>
      )}

      {activeTool === 'calc' && (
        <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-6 space-y-4">
            <h2 className="text-base font-semibold text-[#edf2f7]">
              เครื่องคำนวณต้นทุนและส่วนต่างเบื้องต้น
            </h2>
            <div>
              <label htmlFor="calc-rev" className="block text-xs text-[#cbd5e1] mb-1.5">
                ยอดขาย / รายรับรวม (บาท)
              </label>
              <input
                id="calc-rev"
                type="number"
                value={revenue}
                onChange={(e) => setRevenue(e.target.value)}
                className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] tabular-nums"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </div>
            <div>
              <label htmlFor="calc-cost" className="block text-xs text-[#cbd5e1] mb-1.5">
                ต้นทุนคงที่ / ค่าใช้จ่ายโดยตรง (บาท)
              </label>
              <input
                id="calc-cost"
                type="number"
                value={cost}
                onChange={(e) => setCost(e.target.value)}
                className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] tabular-nums"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </div>
            <div>
              <label htmlFor="calc-fee" className="block text-xs text-[#cbd5e1] mb-1.5">
                อัตราหักค่าธรรมเนียม / ส่วนต่าง (%)
              </label>
              <input
                id="calc-fee"
                type="number"
                step="0.1"
                value={feePercent}
                onChange={(e) => setFeePercent(e.target.value)}
                className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] tabular-nums"
                style={{ fontFamily: 'var(--font-mono)' }}
              />
            </div>
          </div>

          <div className="lg:col-span-6 lg:border-l lg:border-[rgba(148,163,184,0.12)] lg:pl-6 flex flex-col justify-center space-y-4">
            <div className="space-y-3 text-sm tabular-nums">
              <div className="flex items-center justify-between pb-2.5 border-b border-[rgba(148,163,184,0.10)]">
                <span className="text-[#9aa7b8]">ค่าธรรมเนียมตามอัตรา ({feePercent || 0}%)</span>
                <span className="text-[#edf2f7]" style={{ fontFamily: 'var(--font-mono)' }}>
                  {calc.fee.toLocaleString('th-TH', { maximumFractionDigits: 2 })} บาท
                </span>
              </div>
              <div className="flex items-center justify-between pb-2.5 border-b border-[rgba(148,163,184,0.10)]">
                <span className="text-[#9aa7b8]">คงเหลือสุทธิ</span>
                <span
                  className={`text-lg font-semibold ${
                    calc.net >= 0 ? 'text-[#64b891]' : 'text-[#d97373]'
                  }`}
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  {calc.net.toLocaleString('th-TH', { maximumFractionDigits: 2 })} บาท
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-[#9aa7b8]">อัตรากำไรสุทธิ</span>
                <span className="text-[#edf2f7] font-medium" style={{ fontFamily: 'var(--font-mono)' }}>
                  {calc.margin.toFixed(2)}%
                </span>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                onLogToolUse(
                  'บันทึกผลการคำนวณต้นทุน',
                  `รายรับ ${calc.rev.toLocaleString()} · คงเหลือสุทธิ ${calc.net.toLocaleString('th-TH', { maximumFractionDigits: 2 })} บาท (${calc.margin.toFixed(1)}%)`
                );
                onNotify('บันทึกผลลัพธ์ลงใน Activity & Results แล้ว');
              }}
              className="self-start px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs font-semibold cursor-pointer"
            >
              บันทึกผลลงบันทึกกิจกรรม
            </button>
          </div>
        </section>
      )}
    </div>
  );
}
