# ZYRQUEN Ω∞ — Complete Visual Redesign

วันที่ส่งมอบ: 2026-12-05
ขอบเขต: UI/frontend ใน source copy `/home/ubuntu/zyrquenui`

## สิ่งที่เปลี่ยนแปลง

- ปรับ design tokens กลางสำหรับ dark/light theme เป็น Orbital Intelligence palette ใหม่: deep ocean surfaces, Orbital Teal–Sky accent, status colors, elevation, radius และ focus ring
- เพิ่ม shared visual primitives ใน `src/index.css`: orbital shell background, surface card elevation, control states, sidebar surface, section kicker และ responsive tuning
- ปรับ Desktop sidebar, main column, top bar, mobile drawer และ mobile bottom navigation ให้รับ visual system กลางเดียวกัน
- ปรับ default accent preset ที่ใช้จริงใน `src/lib/uiPreferences.ts` จาก purple-blue เป็น `Orbital Teal–Sky` โดยคง preference id เดิมเพื่อ compatibility กับ local storage และ customizer
- ปรับ browser `theme-color` ใน `src/lib/theme.ts` ให้ตรงกับ dark/light palette ใหม่
- ปรับ Home ambient field/wave ให้ใช้ CSS tokens แทน hardcoded palette เดิม
- เพิ่ม Public Website ที่ `/site` ใน source เดิม พร้อม Hero, capability sections, real runtime/auth status และลิงก์เข้าสู่ `/login`
- เชื่อม Public Website กับ `/api/health` และ `/api/auth/status` จริง; หากตรวจไม่ได้จะแสดง `RUNTIME BLOCKED`, `OFFLINE` หรือ `AUTH UNVERIFIED` แทนการสร้างสถานะปลอม
- ยืนยัน Intelligence Command Center ผ่าน flow เดิม `HomeView → /api/conversations/:id/stream → WorkspaceView`; ไม่เพิ่ม response จำลองหรือ provider ใหม่
- คง routing, authentication, API client, backend contract, data loading, fail-closed states และ business logic เดิม
- ไม่เพิ่ม mock repository, fake counts, fake PASS หรือ offline fallback

## หน้าจอที่ได้รับผลจาก shared system

Public Website, Home/Dashboard, Projects/Repository Center, Activity, Settings, Workspace/Repair, Inspect, Analysis, Code Diff, Test Center, Evidence, Tools, Artifacts และ authentication shell ใช้ token และ surface rules ชุดเดียวกันผ่าน shared CSS variables และ layout shell

## Public Website และ Command Center

- Public entry point: `/site`
- Login entry point: `/login`
- Authenticated app: `/` และ query routes เดิม เช่น `/?view=workspace`, `/?view=projects`, `/?view=inspect`
- Public status badge อ่านจาก API จริง; screenshot ที่ได้แสดง `NATIVE CORE READY` จาก runtime ที่ตอบกลับจริงใน sandbox
- Command Center เดิมรองรับ composer, attachment, reasoning mode, model selection, conversation history, streaming response และ Workspace context ตาม existing API/runtime

## Validation จริง

| Command | Result |
|---|---|
| `npm run typecheck` | PASS |
| `npm run lint` | PASS — 0 errors, 14 existing React Hook dependency warnings |
| `npm run build` | PASS — Vite production build completed |
| `npm run test` | PASS — 14 test files, 83/83 tests |

Warnings ที่เหลือเป็น React Hook dependency warnings เดิมใน `App.tsx`, `AuthGate.tsx`, `IntelligenceWorkspaceViews.tsx`, `MemoryWorkflowsView.tsx`, `MultiFileAppBuilder.tsx`, `SettingsView.tsx` และ `WorkflowLogsConsole.tsx`; ไม่ได้ถูกซ่อนหรือปิด lint

## Visual evidence

ภาพทั้งหมดมาจาก source ที่รันจริงผ่าน Webdev preview ที่ port 3000 และเป็น unauthenticated setup/authentication screen เนื่องจากไม่มี credential/session ที่ปลอดภัยสำหรับสร้าง authenticated dashboard evidence

- `evidence/before/mobile-360.png`
- `evidence/before/tablet-768.png`
- `evidence/before/desktop-1440.png`
- `evidence/after/mobile-360.png`
- `evidence/after/tablet-768.png`
- `evidence/after/desktop-1440.png`
- `evidence/public-site/mobile-360.png`
- `evidence/public-site/desktop-1440.png`

Before แสดง palette purple-blue เดิม ส่วน After แสดง Orbital Teal–Sky palette ใหม่ใน mobile, tablet และ desktop

## Safety / delivery status

- ไม่ push, merge, deploy หรือแก้ production
- ไม่แก้ Model Training Architecture, database schema หรือ API contract
- ไม่มี Git metadata ใน source copy จึงไม่มี local commit hash
- ZIP นี้ไม่รวม `node_modules` หรือ `dist` เพื่อหลีกเลี่ยง binary/build cache ขนาดใหญ่; ติดตั้งและ build ใหม่ได้ด้วย `npm install` และ `npm run build`
