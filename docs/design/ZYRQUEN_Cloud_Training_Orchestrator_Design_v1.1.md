ZYRQUEN Cloud Training Orchestrator — Design v1.1

DESIGN ONLY — NOT IMPLEMENTED

«ห้ามนำไปใช้ฝึกจริงจนกว่าจะได้รับ Tier-2 Authorization
ห้ามทับ Checkpoint 6G2 BEST
ห้ามแก้ไข Dataset เดิม
ห้าม Push / Merge / Deploy โดยไม่มีการอนุมัติ»

---

1. หน้าที่หลัก

Orchestrator เป็นตัวควบคุมวงจรการฝึก ไม่ใช่ตัวรันโมเดลเอง

- ตรวจสอบ Training Configuration และ Dataset
- ตรวจสอบสิทธิ์และ Tier-2 HMAC
- ตรวจสอบ Checkpoint และ Resume Identity
- จัดทำ Training Plan แบบ Immutable
- ส่งงานไปยัง Cloud GPU Worker
- ติดตามสถานะและทรัพยากร
- บันทึก Checkpoint และ Evidence
- กู้คืนงานเมื่อ Worker หรือการเชื่อมต่อล้มเหลว
- ป้องกัน Job ซ้ำและ Worker หลายเครื่องทำงาน Job เดียวกัน

2. สถาปัตยกรรม

Mobile Control / Web Dashboard
  สั่งงาน · ดูสถานะ · ตรวจ Evidence
        |
Training API + Security Gate
  Admin · HMAC · Validation · Job Record
        |
Training Orchestrator
  Prepare · Dispatch · Monitor · Recover · Verify
        |
Persistent Job Queue / Dispatcher
  Database-backed · Lease · Fencing · Heartbeat
        |
Cloud GPU Worker
  Train · Evaluate · Save Checkpoint · Report Evidence
        |
Verified Artifact Storage
  Checkpoint · Dataset Manifest · SHA-256 · Run Evidence

3. ส่วนประกอบ

Component| ความรับผิดชอบ
TrainingOrchestrator| ควบคุมวงจร Training
TrainingPlan| เก็บแผนและเงื่อนไขของงานแบบ Immutable
TrainingDispatcher| ส่ง Job ไป Worker
GPUProvider| ติดต่อผู้ให้บริการ GPU
WorkerProtocol| สื่อสารกับ Cloud Worker
CheckpointCoordinator| ตรวจสอบและประสาน Checkpoint
RecoveryCoordinator| กู้คืน Job ข้ามเครื่อง
EvidenceRecorder| เก็บหลักฐานผลการทำงาน
LeaseManager| จัดการสิทธิ์ครอบครอง Job
FencingController| ป้องกัน Worker เก่าทำงานต่อหลังหมดสิทธิ์

4. Interface ที่ต้องล็อกก่อนเขียนโค้ด

TrainingOrchestrator

- "prepare(job_id) -> TrainingPlan"
- "dispatch(plan) -> WorkerAssignment"
- "monitor(job_id) -> JobStatus"
- "recover(job_id) -> RecoveryDecision"
- "verify(job_id) -> EvidenceReport"

ทุก Interface ต้องกำหนด Input Validation, Output Schema, Error Types และ Failure Behavior ก่อน Implementation

TrainingPlan — Immutable

ต้องมีข้อมูล:

- "job_id"
- "dataset_sha256"
- "config_sha256"
- "checkpoint_sha256" (กรณี Resume)
- "model_identity"
- "max_steps"
- "max_gpu"
- "max_ram"
- "max_disk"
- "max_checkpoints"
- "tier2_hmac_id"
- "created_at"
- "expires_at"
- "plan_sha256"

หลังสร้างแล้วห้ามเปลี่ยนค่า หากต้องเปลี่ยน Configuration ต้องสร้าง Plan ใหม่และ Job ใหม่

WorkerProtocol — Orchestrator ↔ Worker

Worker ต้องรายงาน:

- Heartbeat ทุก 30 วินาที
- Current Step
- Loss
- GPU Resource Usage
- Checkpoint SHA-256
- Worker Identity
- Job ID
- Lease Token Version

Orchestrator ส่งคำสั่ง:

- "STOP"
- "CHECKPOINT_NOW"
- "ABORT"

หากขาด Heartbeat เกิน 90 วินาที ให้เปลี่ยนเป็น "WORKER_LOST" และเริ่มกระบวนการตรวจสอบ Recovery

5. Tier-2 Authorization

ก่อนเริ่ม Training จริงต้องตรวจสอบ:

1. HMAC Signature ถูกต้อง
2. Authorization ผูกกับ Job และ TrainingPlan ที่ระบุ
3. HMAC ยังไม่หมดอายุ
4. HMAC ยังไม่ถูกใช้
5. HMAC ถูกใช้ได้เพียงครั้งเดียว
6. การใช้ HMAC ต้องถูกบันทึกใน Audit Log

หากตรวจสอบไม่ผ่าน:

"BLOCKED_AUTHORIZATION"

ห้ามสร้าง Worker และห้ามเริ่ม Training

6. วงจรการทำงานของ Job

CREATED
  -> VALIDATING
  -> PREPARED
  -> QUEUED
  -> PROVISIONING_GPU
  -> WORKER_CONNECTED
  -> TRAINING
  -> CHECKPOINTING
  -> EVALUATING
  -> VERIFYING_EVIDENCE
  -> COMPLETED / FAILED / BLOCKED

TRAINING
  -> WORKER_LOST
  -> RECOVERING
  -> QUEUED
  -> PROVISIONING_GPU
  -> WORKER_CONNECTED
  -> TRAINING

สถานะเพิ่มเติม:

- "BLOCKED_AUTHORIZATION"
- "BLOCKED_RESOURCE"
- "BLOCKED_CHECKPOINT"
- "BLOCKED_RECOVERY"
- "BLOCKED_EVIDENCE"

เงื่อนไขสำคัญ

- GPU ใช้งานไม่ได้ → BLOCKED ไม่เปลี่ยนไปฝึกบน CPU อัตโนมัติ
- Worker ขาดการเชื่อมต่อ → ตรวจสอบสถานะก่อน Recovery
- Checkpoint SHA ไม่ตรง → ปฏิเสธ Resume
- Identity ไม่ตรง → ปฏิเสธ Resume
- Evidence ไม่ครบ → ห้ามประกาศ PASS
- ห้ามสร้าง Checkpoint ทับไฟล์ต้นฉบับ
- ห้ามมี Worker มากกว่าหนึ่งเครื่องที่มีสิทธิ์เขียนผลของ Job เดียวกัน

7. Job Lease และ Fencing

ทุก Job ที่ถูกส่งไป Worker ต้องมี Lease

- Lease มีวันหมดอายุ
- Worker ต้องต่ออายุ Lease ผ่าน Heartbeat
- การต่ออายุต้องตรวจสอบ Worker Identity
- Lease หมดอายุแล้ว Worker เดิมต้องไม่มีสิทธิ์เขียน Checkpoint หรือเปลี่ยนสถานะ Job
- Worker ใหม่ต้องได้รับ Fencing Token รุ่นใหม่
- Storage และ Job State ต้องปฏิเสธคำสั่งจาก Token รุ่นเก่า

จุดประสงค์คือป้องกัน Split-Brain และป้องกัน Worker เก่ากลับมาทำงานซ้ำหลัง Recovery

8. กฎ Recovery ข้ามเครื่อง

1. Worker หลุด → ห้ามเริ่มฝึกใหม่จาก 0 โดยอัตโนมัติ
2. ตรวจสอบ Job State และ Lease ก่อน
3. ค้นหา Checkpoint ล่าสุดที่บันทึกสำเร็จ
4. ตรวจสอบ SHA-256 และ Model Identity
5. ตรวจสอบ Dataset SHA และ Config SHA
6. หาก SHA หรือ Identity ไม่ตรง → "BLOCKED_CHECKPOINT"
7. หากตรวจสอบผ่าน → สร้าง Worker ใหม่
8. ส่ง TrainingPlan เดิมและ Checkpoint SHA เดิม
9. กำหนด Fencing Token ใหม่
10. Resume จาก Step ที่ตรวจสอบได้
11. บันทึก Recovery Evidence
12. เซฟ Checkpoint ใหม่เป็น Version ใหม่เสมอ

หาก Recovery ล้มเหลว ให้เข้าสู่ "BLOCKED_RECOVERY"

ห้าม Retry ไม่จำกัด และห้ามเปลี่ยน Checkpoint หรือ Configuration เองเพื่อให้ระบบกลับมาทำงาน

9. กฎ Evidence

ห้ามประกาศ PASS หรือ COMPLETED หาก Evidence ไม่ครบ

Evidence ที่ต้องมี:

- Checkpoint SHA-256
- Dataset SHA-256
- Config SHA-256
- Model Identity
- Training Plan SHA-256
- Evaluation: Exact Match
- Evaluation: Syntax
- Evaluation: AST
- Evaluation: Functional
- Training Log: Steps
- Training Log: Loss
- GPU Resource Log
- Training Start / End Time
- Worker Identity
- Checkpoint Version
- Recovery Log (ถ้าเคยเกิด Worker Lost)
- Authorization Audit Log

หากขาด Evidence อย่างใดอย่างหนึ่ง:

"BLOCKED_EVIDENCE"

ห้ามแสดง PASS จากข้อมูลที่ไม่ได้ตรวจสอบจริง

10. จุดที่ต้องแก้จากระบบปัจจุบัน

สิ่งที่มีอยู่ตามผลตรวจเดิม

- "apps/core/native/checkpoint.py"
- "apps/core/training_infrastructure/recovery/checkpoint_recovery.py"
- "apps/core/training_infrastructure/gpu/resource_manager.py"
- "apps/api/routers/training.py"
- "apps/api/training_jobs.py"

สิ่งที่ยังต้องพัฒนา

- "apps/core/training/training_orchestrator.py"
- Cloud GPU Provider Adapter
- Persistent Dispatcher
- Worker Protocol
- Lease Manager
- Fencing Controller
- Cross-machine Recovery Integration
- Evidence Verification Integration

ข้อกำหนดการปรับระบบ

- API ทำหน้าที่รับคำสั่งและบันทึก Job
- Dispatcher ส่ง Job ไป Cloud Worker
- Worker ทำหน้าที่ฝึกจริง
- Orchestrator ติดตามและตรวจสอบผล
- ไม่ให้ API Server เป็นตัวฝึกโมเดลเอง
- ไม่ใช้ ThreadPoolExecutor เป็นกลไกหลักสำหรับงานที่ต้องกู้คืนข้ามเครื่อง

11. ข้อบังคับ Governance

- ไม่เปลี่ยน Checkpoint 6G2 BEST
- ไม่แก้ Dataset เดิม
- ไม่ใช้ External Pretrained Weights
- ไม่ใช้ External AI API สำหรับ Model Reasoning / Inference
- ไม่สร้าง Offline Fallback
- ไม่สร้าง Mock Training หรือ Hardcoded PASS
- จำกัด Parameters ≤ 5M
- Sequence Length ≤ 256
- Batch Size ≤ 4
- Steps ≤ 500 ต่อ Experiment
- CPU Threads ≤ 2
- RAM Soft Limit 3.0 GB / Hard Limit 3.5 GB
- Disk Reserve ≥ 2 GB
- New Disk Usage ≤ 1 GB
- Maximum Checkpoints ≤ 10
- Experiment ≤ 1200 วินาที
- Training Loop ≤ 3600 วินาที
- Cloudflare ใช้เป็น Control Plane เท่านั้น
- ห้ามเก็บ Model Weights หรือ Dataset ใน Cloudflare Control Plane
- GPU ผ่าน Outbound-only Tunnel
- ไม่มีการเปิดใช้ GPU แบบเสียเงินโดยไม่มี Tier-2 Authorization
- ห้าม Push / Merge / Deploy โดยไม่มีการอนุมัติ

12. ลำดับพัฒนา

1. ล็อก TrainingOrchestrator Interface
2. ล็อก TrainingPlan Schema
3. ล็อก Job State Machine
4. ล็อก Worker Protocol
5. ออกแบบ Cloud GPU Provider Adapter
6. ออกแบบ Lease และ Fencing
7. ออกแบบ Checkpoint Transfer
8. ออกแบบ Cross-machine Recovery
9. ออกแบบ Evidence Verification
10. พัฒนาและทดสอบทีละ Component
11. ตรวจสอบ Integration ก่อนพิจารณา Tier-2 Authorization

---

สถานะ

- Design v1.1 = DESIGN SPECIFICATION
- Implementation = NOT STARTED
- Cloud GPU Provisioning = NOT IMPLEMENTED
- Cross-machine Recovery = NOT IMPLEMENTED
- Real Training = NOT AUTHORIZED
- Checkpoint 6G2 BEST = PRESERVED
- Existing Dataset = PRESERVED

VERIFIABLE BY EVIDENCE — NOT BY CLAIM

ห้ามเปลี่ยนสถานะเป็น READY, PASS หรือ PRODUCTION จนกว่าจะมีผลทดสอบจริงและหลักฐานครบถ้วน
