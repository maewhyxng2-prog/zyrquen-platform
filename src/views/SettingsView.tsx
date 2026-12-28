import { useEffect, useState, type FormEvent } from 'react';
import { RotateCcw } from 'lucide-react';
import type { RouteKey, UserPreferences } from '../types/zyrquen';
import { NAV_ITEMS } from '../components/layout/Sidebar';

interface SettingsViewProps {
  preferences: UserPreferences;
  onUpdatePreferences: (patch: Partial<UserPreferences>) => void;
  onRequestResetDemo: () => void;
}

export function SettingsView({
  preferences,
  onUpdatePreferences,
  onRequestResetDemo,
}: SettingsViewProps) {
  const [displayName, setDisplayName] = useState(preferences.displayName);
  const [roleLabel, setRoleLabel] = useState(preferences.roleLabel);

  useEffect(() => {
    setDisplayName(preferences.displayName);
    setRoleLabel(preferences.roleLabel);
  }, [preferences.displayName, preferences.roleLabel]);

  const handleSaveProfile = (event: FormEvent) => {
    event.preventDefault();
    onUpdatePreferences({
      displayName: displayName.trim() || 'ผู้ใช้งานต้นแบบ',
      roleLabel: roleLabel.trim() || 'Product Workspace',
    });
  };

  return (
    <div className="max-w-[920px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="pb-5 border-b border-[rgba(148,163,184,0.12)] space-y-1">
        <h1
          className="text-2xl font-semibold text-[#edf2f7]"
          style={{ fontFamily: 'var(--font-display)' }}
        >
          Settings
        </h1>
        <p className="text-sm text-[#8796a9]">
          ปรับแต่งการทำงานของต้นแบบ ZYRQUEN (บันทึกไว้ในเบราว์เซอร์ของคุณเท่านั้น)
        </p>
      </div>

      {/* Profile Preferences */}
      <form
        onSubmit={handleSaveProfile}
        className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-4"
      >
        <div>
          <h2 className="text-base font-semibold text-[#edf2f7]">ข้อมูลโปรไฟล์ในพื้นที่ทำงาน</h2>
          <p className="text-xs text-[#6f7f94] mt-0.5">แสดงในหน้า Dashboard และส่วนล่างของ Sidebar</p>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label htmlFor="pref-name" className="block text-xs text-[#cbd5e1] mb-1.5">
              ชื่อที่แสดง
            </label>
            <input
              id="pref-name"
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            />
          </div>
          <div>
            <label htmlFor="pref-role" className="block text-xs text-[#cbd5e1] mb-1.5">
              บทบาท / ทีม
            </label>
            <input
              id="pref-role"
              type="text"
              value={roleLabel}
              onChange={(e) => setRoleLabel(e.target.value)}
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            />
          </div>
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            className="px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-xs font-semibold cursor-pointer"
          >
            บันทึกโปรไฟล์
          </button>
        </div>
      </form>

      {/* Workspace Behavior */}
      <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-5">
        <div>
          <h2 className="text-base font-semibold text-[#edf2f7]">พฤติกรรมการแสดงผล</h2>
          <p className="text-xs text-[#6f7f94] mt-0.5">การเปลี่ยนแปลงจะมีผลทันที</p>
        </div>

        <div className="space-y-4 divide-y divide-[rgba(148,163,184,0.10)]">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <div>
              <p className="text-sm text-[#edf2f7]">หน้าเริ่มต้นเมื่อเปิดแอป</p>
              <p className="text-xs text-[#6f7f94]">กำหนดหน้าที่จะแสดงเป็นลำดับแรก</p>
            </div>
            <select
              value={preferences.defaultRoute}
              onChange={(e) =>
                onUpdatePreferences({ defaultRoute: e.target.value as RouteKey })
              }
              aria-label="หน้าเริ่มต้นเมื่อเปิดแอป"
              className="h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
            >
              {NAV_ITEMS.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.label}
                </option>
              ))}
            </select>
          </div>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">ยุบ Sidebar เป็นค่าเริ่มต้น (Desktop)</p>
              <p className="text-xs text-[#6f7f94]">แสดงเฉพาะไอคอนเพื่อเพิ่มพื้นที่หน้าจอหลัก</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.sidebarCollapsedByDefault}
              onChange={(e) =>
                onUpdatePreferences({ sidebarCollapsedByDefault: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">โหมดความหนาแน่นสูง (Compact)</p>
              <p className="text-xs text-[#6f7f94]">ลดระยะห่างภายในการ์ดสรุปบนหน้า Dashboard</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.compactDensity}
              onChange={(e) =>
                onUpdatePreferences({ compactDensity: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>

          <label className="flex items-center justify-between gap-4 pt-4 cursor-pointer">
            <div>
              <p className="text-sm text-[#edf2f7]">ลดการเคลื่อนไหว (Reduce Motion)</p>
              <p className="text-xs text-[#6f7f94]">ปิด Transition ที่ไม่จำเป็นขณะใช้งาน</p>
            </div>
            <input
              type="checkbox"
              checked={preferences.reduceMotion}
              onChange={(e) =>
                onUpdatePreferences({ reduceMotion: e.target.checked })
              }
              className="w-4 h-4 accent-[#7aa7d9] cursor-pointer"
            />
          </label>
        </div>
      </section>

      {/* Backend Readiness Note (No fake status or mock server!) */}
      <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-2.5">
        <h2 className="text-base font-semibold text-[#edf2f7]">การเชื่อมต่อข้อมูล (Backend Integration)</h2>
        <p className="text-sm text-[#9aa7b8] leading-relaxed">
          ขณะนี้ต้นแบบยัง <strong className="font-semibold text-[#edf2f7]">ไม่ได้เชื่อมต่อ Backend หรือฐานข้อมูลภายนอก</strong>{' '}
          โดยชั้นข้อมูลถูกแยกไว้ใน Repository Layer (<span style={{ fontFamily: 'var(--font-mono)' }} className="text-xs text-[#cbd5e1]">IZyrquenRepository</span>)
          เพื่อให้เปลี่ยนมาเชื่อมต่อ REST / GraphQL API จริงได้ทันทีหลังสรุปทิศทางผลิตภัณฑ์
        </p>
        <p className="text-xs text-[#6f7f94]">
          โหมดจัดเก็บปัจจุบัน: Local Browser Storage (Demo Data)
        </p>
      </section>

      {/* Reset Demo Data */}
      <section className="rounded-xl bg-[#0e1522] border border-[#d97373]/25 p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-sm font-semibold text-[#edf2f7]">รีเซ็ตข้อมูลตัวอย่าง (Demo Data)</h2>
          <p className="text-xs text-[#9aa7b8] mt-1">
            ล้างการแก้ไขทั้งหมดในเบราว์เซอร์นี้ และคืนค่าข้อมูลโปรเจกต์/ไฟล์กลับเป็นชุดเริ่มต้น
          </p>
        </div>
        <button
          type="button"
          onClick={onRequestResetDemo}
          className="inline-flex items-center justify-center gap-2 px-4 py-2 rounded-lg border border-[#d97373]/40 text-[#d97373] hover:bg-[#d97373]/12 text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap shrink-0"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>รีเซ็ตข้อมูล</span>
        </button>
      </section>
    </div>
  );
}
