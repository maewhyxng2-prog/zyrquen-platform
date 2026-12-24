<div align="center">
  <img src="public/brand/zyrquen-banner.svg" alt="ZYRQUEN Ω∞ — Native General Intelligence" width="840" />

  <br />

  <p>
    <a href="#1-สถาปัตยกรรมเว็บและ-backend-ตามโค้ดจริง"><strong>สถาปัตยกรรมระบบ</strong></a>
    &nbsp;•&nbsp;
    <a href="#2-ความสามารถหลัก-multi-file-app-builder-และ-orchestration-logs-console"><strong>App Builder &amp; Logs</strong></a>
    &nbsp;•&nbsp;
    <a href="#3-เส้นทางพัฒนา-native-model-v7v16-vs-โครงสร้าง-phase-1120"><strong>Native Model &amp; Phases</strong></a>
    &nbsp;•&nbsp;
    <a href="#4-สถานะผลทดสอบจริงบน-workspace-ปัจจุบัน-แยก-pass--fail--blocked--not-run"><strong>ผลทดสอบจริง</strong></a>
    &nbsp;•&nbsp;
    <a href="#5-เอกสารอ้างอิงหลัก"><strong>เอกสารอ้างอิง</strong></a>
    &nbsp;•&nbsp;
    <a href="#6-technical-review--release-governance"><strong>Release Gate</strong></a>
    &nbsp;•&nbsp;
    <a href="#7-capability-gap-audit--extension-roadmap"><strong>Capability Gap Audit</strong></a>
  </p>
</div>

# ZYRQUEN Ω∞

**ZYRQUEN Ω∞** เป็นโครงการวิจัยและวิศวกรรมเพื่อพัฒนาแพลตฟอร์ม AI และระบบ **Native General Intelligence (NGI)** ที่ทำงานบนโครงสร้างพื้นฐานอิสระ (ไม่ใช่ Chatbot-only และไม่นำโมเดลภายนอกมาควบคุมหลัก)

> **ข้อเท็จจริงสำคัญของสถานะปัจจุบัน:**
> - **Native Model Weights:** Repository มี Research/Resume Checkpoint Artifacts จริง (เช่น `resume_10056/CHECKPOINT_10056/v2_exp_from10026_step10056.json.gz`, SHA-256 `54b9ef82807272a996591a54f7fb71f22bab3ee9472237a11a1631591a54f7fb71f`, สถานะ `VERIFIED_FILES_ONLY_NOT_STARTED`) แต่**ยังไม่มี Production-Approved Model Weights** และผล Unseen Execution ยังอยู่ที่ `0%` (`v7`/`v8` `FROZEN`, `v9` `CLOSED_FAIL`, `v10` `V10-D BLOCKED`)
> - **No Fake Results / Fail-Closed:** ไม่มีการสร้างคะแนนประเมินจำลอง และระบบ Production ปฏิเสธการทำงานแบบ Fail-Closed (`503`) เมื่อไม่มีรันไทม์จริง
> - **Technical Review Status:** R6/R7 Technical Closeout และ Tier-3 Review Package อยู่ในสถานะ `READY FOR INDEPENDENT REVIEW`
> - **External Sign-off:** `PENDING` — ยังไม่มีผลตรวจรับจากผู้ตรวจอิสระ
> - **Production Release:** `NOT APPROVED` — ห้ามตีความ Build/CI Readiness หรือ Technical Closeout ว่าเป็นการอนุมัติ Production
> - **R7 Competitive Evaluation:** `PARTIAL` (6 งานเฉพาะทาง ไม่ใช่หลักฐานยืนยันความสามารถระดับ Production); External Agent Comparisons: `NOT_RUN`
> - **Internal Evidence:** `docs/ZYRQUEN_INTERNAL_EVIDENCE_RECORD_TIER3.md` *(หมายเหตุ: ยังไม่ได้สร้างไฟล์นี้ใน Repository จึงยังไม่ทำเป็นลิงก์เพื่อไม่ให้เกิดลิงก์เสีย)*

## เป้าหมายการพัฒนาแพลตฟอร์ม AI Agent (Android-first)

ส่วนนี้กำหนด **เป้าหมายผลิตภัณฑ์และแผนพัฒนา** ไม่ใช่การรับรองว่าความสามารถทั้งหมดมีอยู่แล้วในโค้ดปัจจุบัน

### เป้าหมายผลิตภัณฑ์

พัฒนา ZYRQUEN ให้เป็น AI Agent Platform ที่ใช้งานจาก Android ได้จริง ตั้งแต่รับคำสั่ง วางแผน เรียกใช้ Tools ที่ได้รับอนุญาต จัดการไฟล์/โค้ด รัน Build และ Tests ตรวจสอบผล ซ่อมข้อผิดพลาด และรายงานหลักฐานหรือข้อขัดข้อง โดยไม่สร้าง Mock Capability

### ทิศทางใหม่: Chat-first Terminal Agent

เป้าหมาย UX คือให้ผู้ใช้พิมพ์คำสั่งภาษาธรรมชาติใน Chat เพียงครั้งเดียว แล้วส่งงานผ่าน Workflow ที่ระบบรองรับ โดยไม่ต้องเปิด Terminal แล้วเลือก Tool ทีละรายการด้วยตนเอง ทั้งนี้ UI ต้องแสดงสถานะ ผลลัพธ์ หลักฐาน และข้อจำกัดจาก Backend ตามจริง

**พฤติกรรมที่เชื่อมต่อใน Feature Branch นี้ (ต้องผ่านการทดสอบก่อนรับรอง):**
- Chat ปกติยังส่งข้อความผ่าน `onSendMessage` ไปยังเส้นทางสนทนาปกติ
- เมื่อเปิด Terminal Agent โหมด Inspect จะส่งคำสั่งไปยัง `POST /api/intelligence-workflow/commands` ด้วย `permissionPolicy: read_only`; โหมด Repair ใช้ Workflow/Repo Repair และกำหนด `approval_required`
- Intelligence Workflow Stage ACT ถูกเชื่อมให้เรียก `ToolCenterRegistry.compose_for_goal()` เพื่อเลือก Capability ที่ READY และเป็น `local_readonly` จากนั้นส่ง DAG ไปยัง `execute_orchestrated_plan()` โดยมี execution trace และ QA ต่อ step
- การทำงานอัตโนมัติในเส้นทางนี้จำกัดเฉพาะ local-read-only capabilities เท่านั้น; capability ที่เขียนไฟล์/แก้ Repository หรือมีความเสี่ยงสูงไม่ถูกเปิดให้ auto-run และยังต้องผ่าน Permission/ApprovalGate/Sandbox เดิม
- หากไม่มี Capability ที่เข้าเงื่อนไข ระบบบันทึก `NO_MATCH` และไม่อ้างว่างานสำเร็จ; หาก DAG ไม่ผ่าน QA จะไม่สามารถ claim success
- Terminal Workbench ยังคงเป็น Advanced Tool Console สำหรับผู้ใช้ที่ต้องการเรียก Capability ทีละรายการ; งานหลายขั้นตอนให้เริ่มจาก Chat Agent
- ไม่มี unrestricted host shell และ Gemini External Runtime ยังคงเป็น External Advisory ไม่ใช่ผู้ควบคุม Tool Execution

**เกณฑ์ตรวจรับทิศทางใหม่:** ส่งคำสั่งจาก Chat หนึ่งครั้ง → ได้ Workflow run จริง → Orchestrator เลือก Tool หลายตัว → DAG Executor เรียก Tool และบันทึกผล/QA ต่อ step → เห็น execution trace และ errors จริง → การเขียนไฟล์หรือการแก้ Repository ยังคงผ่าน Permission/Approval/Sandbox เดิม สถานะการเชื่อมต่อใน branch นี้ยังเป็น `IMPLEMENTED — TESTS NOT RUN` จนกว่าจะมีผลทดสอบจริง


### ขอบเขตที่ต้องส่งมอบ

1. **Android-first UI:** Dark Premium interface, Bottom Navigation (Home, Tasks, Chat, Workspace, More), Dashboard, Full-screen Chat, Agent Activity, File Explorer, Code/Diff Viewer, Model/Training Monitor, Sandbox/Security และ Settings
2. **Real Chat Integration:** Chat ต้องเชื่อม Backend/Worker จริง รองรับประวัติสนทนา การแนบไฟล์ Loading/Error/Streaming/Cancel ตามความสามารถที่ Backend รองรับ และ Android keyboard/safe areas
3. **Agent Architecture:** ตรวจสอบและพัฒนา Planner, Orchestrator, Tool Registry, Task Execution, Context/Memory, Workspace, Build/Test Runner และ Error Recovery โดยมีเจ้าของสถานะงานและ Approval ที่ชัดเจนเพียงชุดเดียว
4. **800M Model Adapter:** ตรวจสอบ Architecture, Tokenizer, Checkpoint, Inference และ Evaluation ก่อนพัฒนา Adapter; ต้องทดสอบพฤติกรรมจริงกับ Checkpoint ที่เข้ากันได้ หากไม่มีหรือใช้ไม่ได้ให้รายงาน `BLOCKED`
5. **Tools and Workspace:** File/Code operations, approved Build/Tests, result inspection, repair และ Git operations ต้องผ่าน Registered Tools, Permission Control และ Sandbox
6. **Security:** คง Fail-Closed, Approval, Path Confinement, Workspace Isolation, Resource Limits, Secret Redaction และ Audit Logs; ห้ามเพิ่ม unrestricted host shell หรือเรียก best-effort runner ว่า hardened OS sandbox
7. **Verification:** Unit, Integration, Agent E2E, Chat-to-Worker E2E, Tool Execution, Build/Repair Loop, Sandbox Isolation, Android Responsive และ Model Adapter tests ตามขอบเขตที่มีจริง

### Milestones และเกณฑ์ตรวจรับ

| Milestone | งานหลัก | หลักฐานที่ต้องมี |
| :--- | :--- | :--- |
| M0 — Audit | ตรวจ Branch/Commit/Status, สถาปัตยกรรมและ request path จริง, ระบุ gaps/risks | Baseline SHA, inventory, audit report |
| M1 — Android UI | สร้างหน้าจอและ navigation โดยยึด API จริง | Build, responsive checks, UI tests |
| M2 — Chat Integration | เชื่อม Chat กับ Backend/Worker | Chat-to-Worker E2E และผลจริง |
| M3 — Agent Workflow | Planner/Orchestrator/Tasks/Recovery | Trace ของ task, approval และ tool calls |
| M4 — Workspace & Tools | File operations, patch, build/test ผ่าน sandbox | Diff, command logs, test evidence |
| M5 — 800M Adapter | เชื่อมต่อเมื่อ checkpoint/runtime ผ่านการตรวจ | Model/checkpoint hashes และ E2E |
| M6 — Hardening & Release Review | Security regression, full tests, recovery docs | Test matrix, SHA-256 manifest, known gaps |

### กติกา Git และ Recovery

- ใช้ `main` เป็น **baseline/reference** สำหรับตรวจสอบเท่านั้น; การพัฒนาโค้ดให้เริ่มจาก Feature Branch ใหม่ที่สร้างจาก Base Commit ที่บันทึกไว้
- แสดง Base Commit, Git Diff และรายการไฟล์ที่เปลี่ยนในแต่ละ Milestone
- ห้าม Push, Merge หรือ Deploy โดยไม่มีคำอนุญาตชัดเจน
- ห้าม force-push, rewrite history, ลบข้อมูล หรือเขียนทับ Checkpoint/Dataset เดิม
- เก็บ Recovery Manifest, SHA-256 และขนาดไฟล์สำคัญ พร้อมคำสั่งกู้คืน
- รายงานสถานะเป็น `PASS`, `FAIL`, `BLOCKED` หรือ `NOT RUN` ตามหลักฐานจริงเท่านั้น

**ข้อกำหนดสำคัญ:** การมีหน้า UI, API, Blueprint, test fixture หรือการโหลดโมเดลได้ ไม่ได้พิสูจน์ว่า capability นั้นทำงานครบวงจร ต้องมีการทดสอบจริงและหลักฐานที่ตรวจสอบย้อนกลับได้ก่อนรายงานว่าสำเร็จ

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 1. สถาปัตยกรรมเว็บและ Backend ตามโค้ดจริง

<div align="center">
  <img src="public/brand/readme/architecture-runtime.svg" alt="One Active Runtime Path & Fail-Closed 503 Architecture" width="860" />
</div>

สถาปัตยกรรมหลักของแพลตฟอร์มใน Repository ปัจจุบันมีชุดเดียว (**One Active Runtime Path**):

1. **Root Workspace App (`src/` + `server.ts`, พอร์ต `3000`):**
   - Frontend แบบ Vite + React SPA (`src/`, build output ที่ `dist/`) ให้บริการผ่าน Express (`server.ts`)
   - Backend หลักเรียก `python_core/worker.py` (`zyrquen_core.py`, `db_bridge.py`, SQLite, `python_core/tool_center/`, `python_core/restoreproof_backend/`)
   - **Fail-Closed Runtime (No In-Memory Fallback):** ลบ `src/server/server_fallback.ts` ออกแล้ว — หาก Python worker ไม่พร้อม หรือมีการตั้ง `ZYRQUEN_NODE_FALLBACK=1` API จะปฏิเสธแบบ Fail-Closed ด้วย `HTTP 503 Service Unavailable` (`code: "PYTHON_BACKEND_UNAVAILABLE"`, `nativeCore: "offline"`)
   - รองรับ Workflow Orchestration, `/api/v1/workflows/logs`, `/api/tool-center/execute`, Multi-file App Builder และ RestoreProof
2. **Legacy Monorepo Subdirectories (`apps/`):**
   - ไม่มี `apps/web/` (Next.js) และไม่มี `apps/api/main.py` (FastAPI) ใน Repository ปัจจุบัน (ไม่สร้าง Next.js/FastAPI เพิ่ม เพื่อลดความซ้ำซ้อนและยึด Root App เป็นสถาปัตยกรรมเดียว)
   - ใน `apps/` คงเหลือเฉพาะโมดูล `apps/core/workflow/` (`governance.py`, `models.py`, `store.py`), `apps/core/native/` (`dataset.py`, `dataset_v11.py`) และ `apps/api/routers/admin.py` สำหรับ unit tests ด้าน Tier-2 Governance Core

### Quick Start (Local Development & Verification)

```bash
# 1. ติดตั้ง dependencies แบบ reproducible (npm + package-lock.json)
npm ci

# 2. รันเซิร์ฟเวอร์พัฒนา (Express + Vite SPA + Python Worker ที่พอร์ต 3000)
npm run dev

# 3. ตรวจสอบ Build, Lint, Test Suite และ Production Readiness
npm run build
npm run lint
npm test
npm run verify:ci-repro
npm run verify:prod
```

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 2. ความสามารถหลัก: Multi-file App Builder และ Orchestration Logs Console

<div align="center">
  <img src="public/brand/readme/app-builder-logs.svg" alt="Multi-file Persistent App Builder & Orchestration Logs Console" width="860" />
</div>

### 2.1 Multi-file Persistent App Builder & Real Build Runner (`python_core/tool_center/`)
- **โมดูลหลัก:** [`python_core/tool_center/app_builder.py`](python_core/tool_center/app_builder.py), [`sandbox.py`](python_core/tool_center/sandbox.py), [`software_engineering.py`](python_core/tool_center/software_engineering.py), [`toolkits/development.py`](python_core/tool_center/toolkits/development.py)
- **ความสามารถจริง:**
  - สร้างและแก้ไขโปรเจกต์หลายไฟล์ (`python_cli_app`, `python_service_app`, `python_data_app`, `files`, `patches`, `delete_files`)
  - **Persistent Workspace & History:** เก็บไฟล์ถาวรใต้ `DATA_DIR/sandbox_workspaces/<workspace>` พร้อมระบบ Snapshot, Unified Diff, `read_file` และ Atomic Rollback ใน `.zyrquen_history/`
  - **Restricted Python Execution Runner (ไม่ใช่ OS-level security sandbox):** รันผ่าน `python -I` ใน Temp directory, ลด Environment variables, ตรวจ AST Policy และใช้ `rlimit` แบบ best-effort บน POSIX; ข้อจำกัดเหล่านี้ช่วยลดความเสี่ยง แต่ **ไม่ใช่ขอบเขตความปลอดภัยสำหรับรันโค้ดอันตรายที่ไม่น่าเชื่อถือ** และยังไม่มี Bubblewrap / namespace / seccomp isolation ในเส้นทางที่ตรวจ
  - **Real Build Runner:** ตรวจจริง 3 ด่าน (`python -I -m compileall -q .` + AST/Policy/Secret Lint + `python -I -m unittest discover`) โดยจะ **ไม่รายงาน `VERIFIED`** หากด่านใดไม่ผ่านหรือ `tests_run == 0`
  - **Path Confinement:** ป้องกัน `../`, `\`, Null bytes (`\x00`), Absolute path, Symlink escape และห้ามอ่าน/แก้ไข `.zyrquen_history/` หรือ `.git/`

> **Security boundary:** ค่า `sandbox_isolated` ที่ส่งกลับเป็นสถานะของ runner ตาม implementation ปัจจุบัน ไม่ใช่หลักฐานว่ามี OS-level isolation และไม่ควรใช้รับรองการรันโค้ด adversarial/hostile โดยลำพัง สำหรับงานลักษณะนั้นต้องมี hardened backend เช่น Bubblewrap ที่ทดสอบ namespace, filesystem, network และ resource limits จริงก่อนเปิดใช้งาน

### 2.3 Repository Understanding & Repair Workflow
- **Python Dependency Graph:** `python_core/repo_depgraph.py` สร้าง graph จาก Python AST/imports โดยมีเพดานเริ่มต้น 500 ไฟล์ และ 1,000,000 bytes ต่อไฟล์
- **Repair Integration:** `python_core/intelligence_workflow.py` เรียก dependency graph ในทั้ง isolated-repair path และ repository auto-repair path พร้อมแนบ graph/ordering/conflict evidence
- **Repair Verification:** ใช้ patch policy, isolated workspace verification, tests และ rollback ตาม workflow ที่มีอยู่
- **ขอบเขต:** graph ปัจจุบันเป็น Python-focused; ยังไม่ใช่ multi-language semantic graph สำหรับ JavaScript/TypeScript

### 2.4 Workflow Engine Status
- มี foundational contracts, governance และ SQLite store ใน `apps/core/workflow/{models.py,governance.py,store.py}`
- Central Orchestrator implementation ใน `apps/core/workflow/orchestrator.py` และ registry/DAG/recovery/handler modules **ไม่พบใน audited tree ของ baseline นี้**
- มี tests/tools บางส่วนที่ยัง import `CentralWorkflowOrchestrator` จาก path ดังกล่าว จึงต้อง reconcile imports, tests และเอกสารก่อนอ้างว่า central engine พร้อมใช้งาน
- รายละเอียดช่องว่างและลำดับพัฒนาที่แนะนำ: [Capability Gap Audit](docs/CAPABILITY_GAP_AUDIT_20261218.md)

### 2.2 Orchestration Logs Console
- **Endpoint & UI:**
  - Root Express Server + Python Worker: `GET /api/v1/workflows/logs` และ `GET /api/workflows/logs` ([`server.ts`](server.ts))
  - UI Component: [`src/components/WorkflowLogsConsole.tsx`](src/components/WorkflowLogsConsole.tsx) แสดงผลบนหน้า Console / Settings & Memory Workflows ในแอปหลัก (`src/`)
- **กติกา HTTP Status และ Workflow Isolation:**
  - `401 Unauthorized`: เมื่อยังไม่ได้ยืนยันตัวตน
  - `200 OK`: เมื่อยืนยันตัวตนแล้วและยังไม่มี Log หรือ Workflow Run ของผู้ใช้ จะคืนค่า `{ items: [], active_runs: [] }` (**ไม่คืน `403`**)
  - `403 Forbidden`: เมื่อผู้ใช้ทั่วไป (`user`) ระบุ `run_id` ของผู้ใช้อื่น
  - `400 Bad Request`: เมื่อรูปแบบ `run_id` ไม่ผ่านการตรวจสอบ (`^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$`)
  - `404 Not Found`: เมื่อไม่พบ `run_id` ที่ร้องขอ

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 3. เส้นทางพัฒนา Native Model (`v7`–`v16+`) vs โครงสร้าง Phase 11–20

<div align="center">
  <img src="public/brand/readme/model-roadmap-phases.svg" alt="Native Model Development Path & Phase 11-20 Scaffolding" width="860" />
</div>

> **คำชี้แจงเพื่อไม่ให้ข้อมูลขัดแย้งกัน:**
> - **`Phase 11–20` (`tests_phases/test_phase11.py`–`test_phase20.py` + `docs/PHASE_11_SPEC.md`–`PHASE_20_SPEC.md`):** เป็นเอกสาร Spec และชุดทดสอบโครงสร้างใน Python; **ใน Workspace ปัจจุบันไม่มีโฟลเดอร์ `phases/` (`phases/phase11.py`–`phase20.py` อยู่ในสถานะ `ABSENT`)** และไม่ใช่การฝึกโมเดล PyTorch จริง
> - **`Native Model v11 / v12` (`docs/v12/README.md`)** ยังคงสถานะ **`BLUEPRINT ONLY — LOCKED`** จนกว่า `V10-D` Runtime Closure (PyTorch training + artifact verification) จะผ่านจริง

### 3.1 สถานะ Native Model Versions
| รุ่น | หัวข้อพัฒนา | สถานะปัจจุบัน | น้ำหนักโมเดล (Trained Weights) | เอกสารอ้างอิง |
| :--- | :--- | :--- | :--- | :--- |
| **v7** | Baseline Foundation (`TinyNGI` 2-layer LSTM) | `FROZEN` | ไม่มีใน Repository | `tools/train_nagi_500_v7.py` |
| **v8** | Attention + Pointer-Copy (`BiGRU + Bahdanau + p_gen`) | `FROZEN` | ไม่มีใน Repository | [`docs/V8_SUMMARY.md`](docs/V8_SUMMARY.md), [`docs/V8_EXPERIMENT_CLOSURE_REPORT.md`](docs/V8_EXPERIMENT_CLOSURE_REPORT.md) |
| **v9** | Generalization — Unseen Entity & OOD Template | **`CLOSED_FAIL`** | ไม่มี checkpoint ใน Repository | [`docs/V9_EXPERIMENT_CLOSURE_REPORT.md`](docs/V9_EXPERIMENT_CLOSURE_REPORT.md) |
| **v10** | Relational & Multi-step Reasoning | **Static Contracts Pass; `V10-D` Runtime `BLOCKED`** | ไม่มีใน Repository | [`docs/v10/V10_CLOSURE_STATUS.md`](docs/v10/V10_CLOSURE_STATUS.md) |
| **v11** | Knowledge Integration | **`BLUEPRINT ONLY — LOCKED`** (รอ V10 closure) | ไม่มี | [`docs/PHASE_17_SPEC.md`](docs/PHASE_17_SPEC.md) *(หมายเหตุ: ไม่มีโฟลเดอร์ `docs/v11/` ใน Repo)* |
| **v12** | Adaptive Learning | **`BLUEPRINT ONLY — LOCKED`** (รอ V10/V11) | ไม่มี | [`docs/v12/README.md`](docs/v12/README.md) |
| **v13–v16+** | Planning, Verification, Autonomous NGI | แผนระยะยาว | ไม่มี | [`docs/PHASE_16_SPEC.md`](docs/PHASE_16_SPEC.md), [`docs/PHASE_19_SPEC.md`](docs/PHASE_19_SPEC.md), [`docs/PHASE_20_SPEC.md`](docs/PHASE_20_SPEC.md) |

### 3.2 สถานะ Phase 11–20 Scaffolding Modules (แยก Code / Blueprint / Tested / CI Verified)
*(คงขอบเขตเดิมที่ Phase 20 เป็น Phase สุดท้าย และไม่สร้าง Phase 21 เพิ่ม)*

| Phase | สถานะโมดูล (`phases/`) | Blueprint | Tested (สภาพแวดล้อมปัจจุบัน) | CI Verified |
| :--- | :--- | :--- | :--- | :--- |
| 11 Workspace Intelligence (`tests_phases/test_phase11.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_11_SPEC.md`](docs/PHASE_11_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 12 Native Intelligence Foundation (`tests_phases/test_phase12.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_12_SPEC.md`](docs/PHASE_12_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 13 Knowledge & Data Pipeline (`tests_phases/test_phase13.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_13_SPEC.md`](docs/PHASE_13_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 14 Evaluation & Capability Measurement (`tests_phases/test_phase14.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_14_SPEC.md`](docs/PHASE_14_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 15 Native Model Readiness (`tests_phases/test_phase15.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_15_SPEC.md`](docs/PHASE_15_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 16 Native Reasoning & Planning (`tests_phases/test_phase16.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_16_SPEC.md`](docs/PHASE_16_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 17 Memory & Knowledge Integration (`tests_phases/test_phase17.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_17_SPEC.md`](docs/PHASE_17_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 18 Adaptive Learning & Improvement (`tests_phases/test_phase18.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_18_SPEC.md`](docs/PHASE_18_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 19 Autonomous Capability & Safety Governance (`tests_phases/test_phase19.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_19_SPEC.md`](docs/PHASE_19_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |
| 20 Native Intelligence System Maturity (`tests_phases/test_phase20.py`) | `ABSENT` (ไม่มีโฟลเดอร์ `phases/`) | [`docs/PHASE_20_SPEC.md`](docs/PHASE_20_SPEC.md) | **`FAIL / BLOCKED`** (`ModuleNotFoundError: No module named 'phases'`; ไม่มี `pytest`) | `NOT VERIFIED` |

*(หมายเหตุ: ตัวเลข `60/60 PASSED` ใน [`docs/PHASES_11_20_INDEX.md`](docs/PHASES_11_20_INDEX.md) เป็นผลรันในเครื่องพัฒนาเดิมก่อนการแก้ไขล่าสุด ไม่ใช่ผลยืนยันบน Workspace ปัจจุบัน และ CI Gate `44893016007` เป็นของ Phase 10.9.9 SHA `466b58a75419708a86469f59a903e322d85081d2` ไม่ครอบคลุมงาน Logs Console และ Multi-file App Builder)*

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 4. สถานะผลทดสอบจริงบน Workspace ปัจจุบัน (แยก `PASS` / `FAIL` / `BLOCKED` / `NOT RUN`)

<div align="center">
  <img src="public/brand/readme/verification-matrix.svg" alt="Workspace Verification & Test Health Matrix" width="860" />
</div>

ห้ามนำผลทดสอบจาก Commit เก่ามารวมกับผลบน Workspace ล่าสุด และต้องแยกผลทดสอบชุดนี้จากหลักฐานการตรวจรับ R6/R7 และ Tier-3:

| ชุดทดสอบ / การตรวจสอบ | สถานะ | ผลที่วัดได้จริงบน Workspace ปัจจุบัน |
| :--- | :--- | :--- |
| **Reproducible `npm ci`** (`npm run verify:ci-repro`) | **`PASS`** | ติดตั้งจาก `package-lock.json` สำเร็จ (`436` packages, `lockfile_immutable: true`, `0` mismatches, บันทึก log ใน `tmp/build_ci.log`) |
| **Root Vitest + Express E2E + Fail-Closed 503** (`npm run test`) | **`PASS`** | **19/19 ไฟล์, 92/92 tests ผ่าน** (รวม `fail_closed_503.test.ts`, `/api/v1/workflows/logs` และ App Builder E2E ผ่าน Python worker จริง) |
| **Root TypeScript Check** (`npm run typecheck`) | **`PASS`** | 0 errors |
| **Root ESLint** (`npm run lint`) | **`PASS`** | 0 errors, 0 warnings |
| **Root Vite Build & Production Readiness** (`npm run build` + `npm run verify:prod`) | **`PASS`** | สร้าง `dist/` สำเร็จ, บูตโหมด Production ตอบ `200` (`/`, `/api/health` `nativeCore: "ready"`, `/api/platform/manifest`, `/api/auth/status`), Fail-Closed `503` ผ่าน, และ `repo_docs_and_workflows_alignment: ALIGNED` |
| **Python Core Suites** (`python3 -m unittest python_core/tests/test_continual_learning.py test_p1_benchmark.py test_restoreproof_backend_v1.py test_reality_check_and_restoreproof.py test_intelligence_workflow.py`) | **`PASS`** | **45/45 tests ผ่าน** และ `compileall python_core` ผ่าน (**175 ไฟล์**, 0 Native-Only violations) |
| **Tier-2 Governance Core** (`python3 -m unittest tests/test_tier2_governance_core.py`) | **`PASS`** | **21/21 tests ผ่าน**บน `apps/core/workflow/*` |
| **Phase 11–20 Scaffolding Tests** (`tests_phases/test_phase11.py`–`test_phase20.py`) | **`FAIL / BLOCKED`** | โฟลเดอร์ `phases/` ไม่มีอยู่ใน Workspace ปัจจุบัน (`ModuleNotFoundError: No module named 'phases'`) และไม่มี `pytest` ในระบบ |
| **Legacy `apps/web` / `apps/api` FastAPI Paths** | **`RETIRED / ABSENT`** | ไม่มี `apps/web/` และ `apps/api/main.py` ใน Repository; แยก workflow เดิมออกจากการตรวจเส้นทางหลักแล้ว |

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 5. เอกสารอ้างอิงหลัก

<div align="center">
  <img src="public/brand/readme/docs-constellation.svg" alt="ZYRQUEN Core Documentation Constellation" width="860" />
</div>

- `docs/ZYRQUEN_INTERNAL_EVIDENCE_RECORD_TIER3.md` — Internal Evidence Record, Repository Baseline, R7 Benchmark Findings, SHA-256 Evidence และสถานะ Tier-3 Review *(ยังไม่ได้สร้างไฟล์นี้ใน Repository ปัจจุบัน)*
- [`docs/TIER3_EXTERNAL_REVIEW_PACKAGE.md`](docs/TIER3_EXTERNAL_REVIEW_PACKAGE.md) — เอกสารเตรียมส่งตรวจรับโดยผู้ตรวจอิสระ
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — สถาปัตยกรรมและขอบเขตระบบ
- [`docs/CAPABILITY_GAP_AUDIT_20261218.md`](docs/CAPABILITY_GAP_AUDIT_20261218.md) — Read-only audit ของ Workflow, sandbox security boundary, Repository Understanding และแผนเพิ่มความสามารถ
- [`docs/API_ACCESS.md`](docs/API_ACCESS.md) — การใช้งาน API Key และ Native Inference Endpoint
- [`docs/CLOUD_DEPLOYMENT.md`](docs/CLOUD_DEPLOYMENT.md) — คู่มือการเตรียม Deploy สำหรับสถาปัตยกรรม Vite + React → Express → Python 3.11 Native Worker
- [`docs/V8_SUMMARY.md`](docs/V8_SUMMARY.md) & [`docs/V8_EXPERIMENT_CLOSURE_REPORT.md`](docs/V8_EXPERIMENT_CLOSURE_REPORT.md) — สรุปการปิดการทดลอง `v8`
- [`docs/V9_EXPERIMENT_CLOSURE_REPORT.md`](docs/V9_EXPERIMENT_CLOSURE_REPORT.md) — ผลทดลองจริง `v9` และข้อสรุป `CLOSED_FAIL`
- [`docs/v10/V10_CLOSURE_STATUS.md`](docs/v10/V10_CLOSURE_STATUS.md) & [`docs/v12/README.md`](docs/v12/README.md) — สถานะ `V10-D BLOCKED` และ Blueprint `v12` ที่ยัง `LOCKED`
- [`docs/PHASES_11_20_INDEX.md`](docs/PHASES_11_20_INDEX.md) & [`docs/engineering/ZYRQUEN_PHASE_READINESS.md`](docs/engineering/ZYRQUEN_PHASE_READINESS.md) — ดัชนีและสถานะความพร้อม
- [`docs/model-training/RESUME_TRAINING_GUIDE.md`](docs/model-training/RESUME_TRAINING_GUIDE.md) — คู่มือกู้คืนและตรวจสอบ Checkpoint (รวม Step 6000 และ Step 6600 `check_file2.zip` ผ่าน `tools/recover_step6600.py` และ `run_step6600_continual_training.py --verify-only`)

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

## 6. Technical Review & Release Governance

<div align="center">
  <img src="public/brand/readme/governance-gate.svg" alt="Technical Review, Release Gate & Evidence Integrity" width="860" />
</div>

### 6.1 Repository Review Baseline

| รายการ | สถานะ |
| :--- | :--- |
| Branch | `main` (หมายเหตุ: Workspace ที่นำเข้าไม่มี `.git` metadata — `has_git_metadata: false`) |
| Baseline HEAD | `1a5914667d4ab832856a4d0b997e69714da3eb82` (อ้างอิงตามเอกสาร Baseline) |
| Working Tree | `CLEAN` (ตามรายงาน Baseline) |
| R6 Technical Closeout | `12043d8` |
| R7 Technical Closeout | `3257d5b` |
| Internal Evidence Record | `docs/ZYRQUEN_INTERNAL_EVIDENCE_RECORD_TIER3.md` |

### 6.2 R7 Competitive Evaluation

- Competitive Benchmark: `PARTIAL`
- `cand_beats_baselines`: ใช้เงื่อนไขประเมิน 6 ข้อ
- `external_agent_comparisons`: `NOT_RUN`
- 20-case benchmark: `UNVERIFIED`
- R7 `.pt` / `.ckpt`: `NOT FOUND IN INSPECTED PATHS`

ห้ามสรุปว่าเงื่อนไขทั้ง 6 ข้อผ่านทั้งหมดจากสถานะ `PARTIAL` เพียงอย่างเดียว และห้ามเหมารวมว่าไม่มี Checkpoint อยู่ในทุกพื้นที่จากการค้นหาเฉพาะเส้นทางที่ตรวจแล้ว

### 6.3 Release Gate

| Gate | Status |
| :--- | :--- |
| Technical Closeout | `READY FOR INDEPENDENT REVIEW` |
| External Sign-off | `PENDING` |
| Production Release | `NOT APPROVED` |

การปิดงานด้านเทคนิคไม่ถือเป็นการอนุมัติ Production โดยอัตโนมัติ ต้องมีผลตรวจรับจากผู้ตรวจอิสระและการอนุมัติตาม Governance ก่อน

### 6.4 Evidence Integrity

- แยกผลตรวจที่มีหลักฐานจากผลที่ผู้ใช้รายงาน
- แยก `PASS`, `PARTIAL`, `NOT_RUN`, `UNVERIFIED` และ `BLOCKED`
- ไม่สร้าง Mock Evidence หรือผลทดสอบจำลอง
- ไม่อ้างผลจาก Commit เก่าเป็นผลยืนยันของ Baseline ปัจจุบัน
- รักษาหลักฐาน R6 และ `resume_10056/` โดยไม่แก้ไข

## 7. Capability Gap Audit & Extension Roadmap

ผลตรวจแบบ Read-only ของ baseline `0aae67c242069a521414635a9c45a9ca7f2199e1` แยกความสามารถที่มีอยู่แล้วออกจากสิ่งที่ยังขาด โดยไม่อ้างว่ามีการรัน Runtime Tests ในการตรวจครั้งนี้:

1. **Security:** ยกระดับ Python restricted runner เป็น OS-level sandbox แบบเลือกใช้และ fail-closed เมื่อบังคับใช้ hardened mode; ต้องทดสอบ namespace, filesystem, network และ resource limits จริงก่อนเปิดใช้
2. **Repository Understanding:** ขยาย Python AST dependency graph ไปสู่ JavaScript/TypeScript ด้วย parser adapter เช่น Tree-sitter พร้อมระบุ graph completeness และ unresolved references
3. **Workflow:** reconcile Central Workflow Engine ที่มี foundational contracts/governance/store กับ imports/tests ที่อ้างถึง orchestrator path ซึ่งไม่มีใน baseline
4. **Evaluation:** ใช้ SWE-bench Verified เป็น external repair evaluation และพิจารณา SWE-smith เป็นแหล่งสร้างโจทย์หลังตรวจ provenance, deduplication และ leakage

**ไม่แนะนำให้ติดตั้ง LangGraph, OpenHands หรือ SWE-agent เป็น controller ชุดที่สองในตอนนี้** เพราะ ZYRQUEN มี native repair workflow และ tool execution path อยู่แล้ว ควรเลือกแนวคิดที่ขาดจริงและรักษา single owner สำหรับ workflow state, approval, recovery และ evidence

รายละเอียดไฟล์ หลักฐาน ข้อจำกัด และลำดับดำเนินงาน: [`docs/CAPABILITY_GAP_AUDIT_20261218.md`](docs/CAPABILITY_GAP_AUDIT_20261218.md).

**Evidence boundary:** เอกสารนี้เป็น source/configuration audit เท่านั้น ไม่ใช่ผล runtime verification, ไม่ได้ติดตั้ง dependencies, ไม่ได้ฝึกโมเดล และไม่รับรอง capability gain

<div align="center">
  <img src="public/brand/readme/zyrquen-divider.svg" alt="" width="840" />
</div>

---

<div align="center">
  <img src="public/brand/zyrquen-logo.svg" alt="ZYRQUEN Ω∞" width="210" />
  <br />
  <sub><strong>ZYRQUEN Ω∞</strong> · Independent Native General Intelligence Research &amp; Engineering Platform</sub>
</div>
