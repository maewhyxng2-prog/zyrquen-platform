# ZYRQUEN V2 — Google Colab (Tesla T4 GPU) Setup & Resume Guide

คู่มือติดตั้งและใช้งานชุดพัฒนา **ZYRQUEN V2 Native PyTorch CUDA Backend** บน Google Colab (Tesla T4 GPU) เพื่อฝึกต่อจาก Checkpoint เดิม (`v2_teacher_transfer_run5000_step6000.json.gz`) ไปยัง Global Step 7000 อย่างตรวจสอบย้อนกลับได้

---

## 1. เลือก Runtime เป็น Tesla T4 GPU

1. เปิด Google Colab
2. ไปที่เมนู **Runtime -> Change runtime type**
3. เลือก **Hardware accelerator: T4 GPU** แล้วกด **Save**
4. ตรวจสอบอุปกรณ์ใน Cell แรก:
   ```python
   !nvidia-smi
   import torch
   print("torch:", torch.__version__, "| cuda:", torch.cuda.is_available(), "| device:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)
   ```

---

## 2. แตกไฟล์แพ็กเกจและติดตั้ง Dependencies

อัปโหลดไฟล์ `tools/training/zyrquen_v2_cuda_package.zip` ไปยัง `/content/` แล้วรันคำสั่ง:

```bash
!mkdir -p /content/zyrquen-v2-cuda
!unzip -o /content/zyrquen-platform/tools/training/zyrquen_v2_cuda_package.zip -d /content/zyrquen-v2-cuda
%cd /content/zyrquen-v2-cuda
!pip install -q -r requirements-colab.txt
```

---

## 3. เตรียม Checkpoint ต้นฉบับ (ห้ามเขียนทับต้นฉบับ)

วางไฟล์ Checkpoint ต้นฉบับและชุดข้อมูลฝึกไว้ในโฟลเดอร์แยก:
- Checkpoint: `/content/zyrquen-resume/checkpoints/v2_teacher_transfer_run5000_step6000.json.gz`
- ตรวจสอบ SHA-256 และโครงสร้างพร้อมแปลงเป็น PyTorch `.pt` ในโฟลเดอร์ใหม่:

```bash
!python3 tools/convert_legacy_checkpoint.py \
  --source /content/zyrquen-resume/checkpoints/v2_teacher_transfer_run5000_step6000.json.gz \
  --output /content/zyrquen-resume/converted_pt/v2_step6000_cuda.pt
```

ตรวจสอบผลลัพธ์ต้องแสดง:
- `status: "CONVERTED_AND_VERIFIED"`
- `vocabulary_compatible: true`
- `max_weight_preservation_diff <= 1e-6` (float32)
- `global_step: 6000`
- `optimizer_state_available: true` (หาก checkpoint ไม่มี m_state/v_state สคริปต์จะแจ้งตรง ๆ และไม่สร้างปลอม)

---

## 4. รัน Pre-Training Verification Suite บน T4 GPU

```bash
!python3 tools/verify_cuda_backend.py \
  --checkpoint /content/zyrquen-resume/checkpoints/v2_teacher_transfer_run5000_step6000.json.gz
```

รายการที่ต้องผ่าน (`"passed": true`) ก่อนเริ่มฝึก:
1. `cuda_device.cuda_available == true` และแสดงชื่อ `Tesla T4`
2. `device_placement.all_on_target_device == true` (ทุก parameter, buffer, input, output อยู่บน CUDA)
3. `legacy_vs_cuda_forward_parity.passed == true`
4. `legacy_vs_cuda_loss_parity.passed == true`
5. `parameter_mapping_integrity.passed == true`
6. `gradient_verification.passed == true`
7. `optimizer_parameter_delta.passed == true` (`l2_delta > 0`)
8. `checkpoint_save_reload.passed == true`

---

## 5. ฝึกต่อจาก Step 6000 ถึง Step 7000 (บันทึกทุก 50 Steps ใน Directory ใหม่)

```bash
!CUDA_DEVICE_ORDER=PCI_BUS_ID \
  PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True \
  CUDA_MODULE_LOADING=LAZY \
  python3 tools/resume_training.py \
  --out-dir /content/zyrquen-resume/checkpoints \
  --step 6000 \
  --target-step 7000 \
  --chunk-steps 50 \
  --backend cuda \
  --require-cuda \
  --train-file /content/path/to/train.jsonl
```

ระบบจะ:
- ตั้งค่าและตรวจตัวแปรสภาพแวดล้อม CUDA (`CUDA_VISIBLE_DEVICES`, `CUDA_DEVICE_ORDER`, `PYTORCH_CUDA_ALLOC_CONF`, `CUDA_MODULE_LOADING`) และยืนยัน `--backend cuda` ก่อนโหลดโมเดล
- ตรวจสอบ SHA-256 และสถานะ Optimizer/Continual-Learning อัตโนมัติ (หากไม่ผ่านหรือไม่มี GPU จะหยุดทันที)
- ฝึกต่อบน Tesla T4 GPU (พร้อม TF32 / cuDNN benchmark) และบันทึก Checkpoint + `.sha256` sidecar ทุก 50 Steps โดยไม่เขียนทับไฟล์ Step 6000 ต้นฉบับ
