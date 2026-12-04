# ZYRQUEN Native V2 — Resume Training & Verification Guide

คู่มือนี้กำหนดขั้นตอนมาตรฐานของ ZYRQUEN สำหรับการตั้งค่าสภาพแวดล้อม ตรวจสอบความถูกต้องของ Checkpoint ตาม manifest ใน **PR #56** และฝึกต่อจากจุดที่ค้างอยู่ (`v2_continued_step4025.json.gz`, `v2_teacher_transfer_step5000.json.gz`, หรือ `v2_teacher_transfer_run5000_step6000.json.gz`) โดยไม่ละเมิดนโยบาย Native-Only

---

## 1. ขอบเขตและหลักเกณฑ์การทดลอง (ZYRQUEN Standard Policy)

- **Native Core Only:** ใช้ `PureNativeTransformerLMV2` และ `PureContinualTrainerV2` เท่านั้น ห้ามใช้ pretrained weights จากภายนอก และห้ามเรียก external inference API
- **Storage Boundary:** ไฟล์ checkpoint (`.json.gz`) ถูกเก็บใน Colab / Cloud Storage (`/content/zyrquen-resume/checkpoints/`) ส่วน GitHub เก็บเฉพาะรายงานการทดลองและ SHA-256 manifest
- **Non-Overwrite:** ห้ามเขียนทับไฟล์ checkpoint เดิม ให้บันทึกชื่อไฟล์ run ใหม่เสมอ (เช่น `v2_teacher_transfer_run4025_step...` หรือ `v2_teacher_transfer_run6000_step...`)
- **Candidate Hold:** Checkpoint ใหม่ทุกตัวมีสถานะ `CANDIDATE — NOT PROMOTED` จนกว่าจะผ่านการโหลดซ้ำใน runtime ใหม่และเทียบผลบนชุด held-out ที่แยกขาดจากข้อมูลฝึก

---

## 2. รายการตรวจสอบ Checkpoint ก่อนเริ่มฝึกใหม่ (Pre-Training Verification Checklist)

ก่อนรัน `train_steps()` ให้ตรวจสอบตามลำดับทั้ง 6 ข้อต่อไปนี้:

1. **ตรวจพื้นที่เก็บไฟล์ (`OUT_DIR`)**
   - ยืนยันว่าโฟลเดอร์ `/content/zyrquen-resume/checkpoints` มีไฟล์ `.json.gz` อยู่จริง
   - หมายเหตุใน Colab: คำสั่ง shell ต้องนำหน้าด้วย `!` เสมอ (เช่น `!python3 tools/resume_v2_lab.py ...`)
2. **ตรวจ SHA-256 เทียบ PR #56 Manifest**
   - ตรวจ `v2_continued_step4025.json.gz` (`f4b33c82a27a0a3f05b468d2ff1cf297746f7a3aa85ecbc03ff0093f34c75314`)
   - ตรวจ `v2_teacher_transfer_step5000.json.gz` (`76c85f56c615590906bee1f7893e22301f7be1d430130cd2b882e1921d9d72ed`)
   - ตรวจ `v2_teacher_transfer_run5000_step6000.json.gz` (`3b7f0ed4de259a0b1db2135caf193c074409cadb3a599ae4656cfd4b3dffbca7`) และชุด 5025–5975 ทั้งหมด
   - หากมีไฟล์ใด `MISMATCH` ให้หยุดทันทีและห้ามโหลดเข้าฝึกต่อ
3. **ตรวจ Fresh-Runtime Reload**
   - โหลดด้วย `PureContinualTrainerV2.load_checkpoint(..., expected_sha256=..., resume_optimizer=True, restore_continual_state=True)`
   - ยืนยันว่า `trainer.global_step` ตรงกับเลข step ในชื่อไฟล์ (เช่น `4025` หรือ `6000`)
4. **ตรวจ Optimizer และ Continual-Learning State**
   - ยืนยันว่า `trainer.m_state` และ `trainer.v_state` ไม่ว่างเปล่า
   - ตรวจจำนวน `trainer.replay_buffer`, `trainer.anchor_params` และ `trainer.importance_diag`
5. **แยก Held-Out Validation Split ให้ชัดเจน**
   - ตรวจสอบว่าชุด `transfer_val` (4 ตัวอย่าง) และชุดทดสอบอิสระไม่ซ้ำซ้อนกับ `train_texts`
6. **บันทึกผล Baseline เทียบก่อนฝึก (Pre-Resume Benchmark)**
   - รัน `evaluate_texts()` บนชุด `transfer_val` เทียบ Step 5000 baseline ก่อนเริ่มอัปเดตน้ำหนักรอบใหม่

---

## 3. วิธีใช้งานใน Jupyter Notebook (`tools/training/experiments_native_training_lab.ipynb`)

1. เปิด `tools/training/experiments_native_training_lab.ipynb` บน Google Colab
2. รัน **Cell 1** เพื่อตั้งค่า `REPO_DIR`, `OUT_DIR` และนำเข้าฟังก์ชันจาก `python_core` และ `tools`
3. รัน **Cell 2** (`verify_checkpoint_hash(step)` และ `verify_all_pr56_checkpoints`) เพื่อตรวจความถูกต้องของ SHA-256 ก่อนโหลด
4. ใน **Cell 3** เลือก `TARGET_CHECKPOINT`:
   - ค่าเริ่มต้น `"v2_teacher_transfer_run5000_step6000.json.gz"` เพื่อฝึกต่อจาก Step 6000 ไปยัง Step 7000
   - หรือเลือก `"v2_continued_step4025.json.gz"` / `"v2_teacher_transfer_step5000.json.gz"` / `"latest_auto"`
5. รัน **Cell 4** เพื่อทดสอบ Step 6000 เทียบ Step 5000 บนชุด `transfer_val` (กำหนด `VAL_FILE`)
6. รัน **Cell 5** (`TARGET_STEP = 7000`) เพื่อฝึกต่อทีละ 25 steps พร้อมสร้าง `.sha256` sidecar อัตโนมัติ และรัน **Cell 6** เพื่อตรวจความสมบูรณ์หลังฝึกจบ

---

## 4. คำสั่ง CLI สำหรับ Terminal หรือ Colab Shell (`!` นำหน้าเมื่ออยู่ใน Colab)

- ตรวจสถานะ Colab TPU / TorchTPU / CPU Runtime ก่อนฝึก (ไม่ติดตั้งแพ็กเกจเพิ่ม):
  ```bash
  !python3 tools/tpu_probe.py
  ```
- ตรวจ SHA-256 ตาม PR #56 manifest และคืนค่าสถานะ Optimizer/Trainer จาก Step 6000:
  ```bash
  !python3 tools/resume_training.py \
    --out-dir /content/zyrquen-resume/checkpoints \
    --step 6000 \
    --verify-only
  ```
- ฝึกต่อจาก Step 6000 (`v2_teacher_transfer_run5000_step6000.json.gz`) ไปยัง Step 7000 (Pure Native V2 ทำงานได้ทั้งเมื่อ Colab จัดสรร `v5e-1`/`v6e-1 TPU` และ CPU):
  ```bash
  !python3 tools/resume_training.py \
    --out-dir /content/zyrquen-resume/checkpoints \
    --step 6000 \
    --target-step 7000 \
    --chunk-steps 25 \
    --train-file /path/to/train.jsonl
  ```
- โหลด Step 6000 และวัดผลเทียบ Step 5000 บนชุด held-out transfer-validation:
  ```bash
  !python3 tools/eval_step6000_vs_step5000.py \
    --out-dir /content/zyrquen-resume/checkpoints \
    --val-file /path/to/transfer_val.jsonl
  ```

---

## 5. การกู้คืนและตรวจสอบ ZYRQUEN V2 Step 6600 (ห้ามลดเป้าหมายหรือเขียนทับต้นฉบับ)

ไฟล์ Checkpoint ของ Step 6600 ที่บันทึกอ้างอิงไว้ในโค้ดหลักคือ `check_file2.zip` (`SHA-256: 2064faf0981d2d9ab9f68632ca76b06080a4d85858c766e0820efba6b9018471`) หรือไฟล์ `v2_*step6600*.json.gz` / `.pt`

0. **เตรียมชุดฝึกและตรวจ Pipeline/Corpus ให้พร้อม (ไม่แตะต้อง Checkpoint ต้นฉบับ):**
   ```bash
   !python3 tools/prepare_training_suite.py --require-cuda
   ```
   - สร้างและตรวจ SHA-256 ของชุดข้อมูลฝึก (`phase1_train.jsonl`, `phase2_train.jsonl`), ตรวจ Leakage กับชุด Unseen/Val/Held-out, รัน Dry-Run ของ `PureContinualTrainerV2` และตรวจความพร้อมของ Checkpoint 6600 + GPU แบบ Fail-Closed

1. **ค้นหาและตรวจ SHA-256 + สถานะ Optimizer/History แบบอ่านอย่างเดียว (หลัง Mount Google Drive แล้ว):**
   ```bash
   !python3 tools/recover_step6600.py \
     --stage-dir /content/zyrquen-resume/recovered_step6600 \
     --require-cuda
   ```
   - สคริปต์จะค้นหาทั้ง `check_file2.zip`, `*step6600*`, `*step6550*`, `*step6500*`, `v2_*step*.json.gz` และไฟล์ประวัติ (`*history*`, `*manifest*`, `*training*log*`) โดยไม่แตะต้องไฟล์ต้นฉบับ
   - หากยังไม่มี GPU หรือไม่พบไฟล์/SHA-256 ไม่ตรง ระบบจะรายงาน `ready_to_resume_training: false` และไม่เริ่มฝึก

2. **ตรวจสอบไฟล์ที่กู้คืนได้โดยตรง (`--verify-only`):**
   ```bash
   !python3 python_core/v2/run_step6600_continual_training.py \
     --checkpoint /content/zyrquen-resume/recovered_step6600/check_file2.zip \
     --verify-only \
     --require-cuda
   ```

3. **ฝึกต่อจาก Step 6600 เมื่อผ่านทั้ง Checkpoint Gate และ GPU Gate แล้วเท่านั้น (บันทึกลง `--output-root` ใหม่เสมอ):**
   ```bash
   !python3 python_core/v2/run_step6600_continual_training.py \
     --checkpoint /content/zyrquen-resume/recovered_step6600/check_file2.zip \
     --output-root /content/zyrquen-resume/step6600_continual_runs \
     --require-cuda
   ```
