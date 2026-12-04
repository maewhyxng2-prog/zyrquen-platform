# Coding Learnability Handoff

วันที่ตรวจ: 2026-12-02

## Generated Dataset Follow-up

สร้างชุดใหม่สำเร็จที่ `data/coding_learnability_missing_return_v1_20261202/` โดยไม่เขียนทับ `coding_hard_v2`:

| Split | จำนวน | Buggy expected FAIL | Fixed expected PASS | Template family |
|---|---:|---:|---:|---|
| Train | 1,000 | 1,000 | 1,000 | arithmetic 700, list 150, string 150 |
| Val | 50 | 50 | 50 | dictionary 25, conditional 25 |
| Unseen | 100 | 100 | 100 | nested logic 100 |

ผล acceptance: **PASS**; exact/structural duplicate = 0, cross-split prompt overlap = 0, missing support files = 0, token length <= 256, dataset integrity = PASS. สร้าง candidate ทั้งหมด 1,410; ปฏิเสธ 260 รายการโดยมีเหตุผล structural duplicate 219 และ token length เกิน 256 จำนวน 41 รายการ ไม่มีการเติมจำนวนด้วยตัวอย่างซ้ำ.

ไฟล์และ SHA-256:

| ไฟล์ | SHA-256 |
|---|---|
| [train.jsonl](../data/coding_learnability_missing_return_v1_20261202/train.jsonl) | `4dcf85c4888eb5e08230fc1dff955416c0640d931e0b7d537e9be5ad5f16bdc3` |
| [val.jsonl](../data/coding_learnability_missing_return_v1_20261202/val.jsonl) | `96bbea8b9b0ef5a03fe459697106efd0999d61b6d8dc37e1ee88b3a00cbe0790` |
| [unseen.jsonl](../data/coding_learnability_missing_return_v1_20261202/unseen.jsonl) | `e227de8564d0f9acdd2f3dc7c7f9b715f781ce4b12da01bce1e958903d3b2b70` |
| [generation_report.json](../data/coding_learnability_missing_return_v1_20261202/generation_report.json) | `d264429e5b1c174b2f2421eae4b73176f051252c5180290d0b315a8c4b155dc5` |
| [rejected_examples.jsonl](../data/coding_learnability_missing_return_v1_20261202/rejected_examples.jsonl) | `1099c7d7206a3782e8705601d7e0fb3f7c4b63771761261f6943368d849a5493` |
| [manifest.json](../data/coding_learnability_missing_return_v1_20261202/manifest.json) | `3670a79235d3891e49b8eaac11bba275a89f828acb57567f2a35dad9fcea627d` |

ชุดเดิม `data/coding_hard_v2` ยังคงมีผลตรวจ FAIL ตามหัวข้อก่อนหน้า; ผลนั้นไม่ใช่ผลของ dataset รุ่นใหม่นี้. การสร้างและตรวจชุดใหม่ไม่เรียก optimizer, ไม่อ่าน/แก้ checkpoint และไม่เริ่ม training.

## ผลตรวจ

| รายการ | สถานะ | หลักฐาน |
|---|---|---|
| Baseline 24,024 parameters | **FAIL (รายงานเดิม); provenance ยังไม่ครบ** | `pilot1_result.json` ใน local workspace ระบุ `FAIL / training_no_change` แต่ไม่มี model config หรือ checkpoint hash ที่ยืนยันว่าเป็น baseline 24,024 โดยตรง |
| Loss = 0.0 | **ERROR / ไม่มีหลักฐานยืนยัน** | ไม่พบ metric log ที่ผูกกับ baseline 24,024; `checkpoints/pilot1/train.log` เป็นอีกชุดที่บันทึก loss ไม่เป็นศูนย์ แต่ระบุเอกลักษณ์โมเดลไม่ได้ |
| Gradient norm / numeric parameter delta ของ baseline | **ERROR / ไม่มีข้อมูล** | report เดิมมีเพียงข้อความว่า parameters ไม่เปลี่ยน ไม่มี gradient norm หรือขนาด delta เชิงตัวเลข; เพิ่ม telemetry สำหรับ fresh run แล้ว |
| Prompt conditioning / mode collapse ของ baseline | **ERROR / ไม่มี generation evidence** | ไม่มี prediction log ของ baseline; evaluator ใหม่รายงาน exact match, functional pass, prediction diversity และสัญญาณ collapse จาก generation จริง |
| Prompt masking | **FAIL เดิม, FIXED ในโค้ด** | `encode_sft_pair()` สร้าง causal-shifted labels อยู่แล้ว แต่ SFT train/eval เคย shift ซ้ำอีกครั้ง; helper ใหม่ใช้ labels ตรง ๆ และ reject batch ที่ไม่มี supervised token |
| Architecture `d_model=128, n_layers=4` | **PASS ที่ vocab=1,000** | จำนวน estimate และจำนวนจากโมเดลจริงตรงกันที่ **931,968** parameters; เพดาน 5,000,000 ผ่าน ค่า vocab จริงยังต้องยืนยันจาก tokenizer ของ dataset ใหม่ |
| Dataset 1,000 / 50 / 100 | **FAIL** | hash ของไฟล์ตรง manifest แต่พบ train **22**, val **4**, unseen **20**; prompt ซ้ำข้าม train/val, train/unseen และ val/unseen อย่างละ 2 |
| Dataset target/test integrity | **FAIL** | มี multi-file records 8 รายการที่ไม่มี `support_files`; reference `fixed_code` ผ่าน functional tests Val **3/4** และ Unseen **18/20** (exact match กับ `fixed_code` 100% ทั้งสอง split) |
| Training | **BLOCKED** | ไม่มีการฝึกหรือ optimizer step; ต้องผ่าน Tier-2 Single-use HMAC และ dataset gate ก่อน |

ผล functional ของ `fixed_code` เป็นการตรวจคุณภาพ test/data เท่านั้น ไม่ใช่ผลความสามารถของโมเดล และไม่ใช่ PASS ของ experiment.

Checkpoint pilot1 ทั้งสามไฟล์ไม่ถูกเปิดหรือแก้ไข; SHA-256 ปัจจุบันตรงกับ manifest:

- step 300: `875f55cb5829d401b8cc1d40e5c6fbc05aebae5b67566139da4b5cb3df75ed03`
- step 400: `03fc4a4cee570cd12f38dba951146fad4d87b79c517339921829b704c2dfb6b4`
- step 500: `c463fe842143655270f5cdc3403e243ace38a8a381d8b9a148cdfb6c6df47e87`

## Fresh Pipeline

1. จัดเตรียม dataset ใหม่ให้มี train 1,000 / val 50 / unseen 100, ไม่มี prompt leakage และแนบไฟล์ประกอบทุก multi-file task
2. ใช้ tokenizer จริงส่ง `vocab_size` เข้า read-only preflight:

   ```bash
   PYTHONPATH="$PWD:$PWD/apps/api" python tools/preflight_coding_learnability.py \
     --dataset-dir <verified-dataset-dir> --vocab-size <tokenizer-vocab-size>
   ```

3. สร้าง fresh run ผ่าน Central Workflow และ Tier-2 Single-use HMAC ที่ตรวจสอบ/consume จริงเท่านั้น ห้ามเรียก training function โดยสร้าง approval context เอง
4. หลัง training ที่ได้รับอนุมัติ ใช้ `evaluate_coding_model(model, tokenizer, records)` บน Val/Unseen; ระบบจะ generate บน CPU และรัน `test_code` ใน isolated sandbox พร้อมรายงาน functional pass, exact match, output diversity และ per-task failure

Preflight นี้อ่าน dataset และสร้างโมเดลใน memory เพื่อวัด parameter count เท่านั้น ไม่เปิด checkpoint, ไม่สร้าง checkpoint และไม่เริ่ม training.

## ไฟล์ที่เปลี่ยน

- `apps/core/native/train/__init__.py`: แก้ SFT label alignment และเพิ่ม gradient norm / parameter delta telemetry สำหรับ run ใหม่
- `apps/core/native/config.py`: เพิ่ม factory architecture สำหรับ coding learnability โดยไม่เปลี่ยน default config เดิม
- `apps/core/native/evaluation/coding.py`: เพิ่ม CPU generation และ functional evaluator สำหรับ code tasks
- `apps/core/native/evaluation/__init__.py`: export coding evaluator
- `tools/preflight_coding_learnability.py`: เพิ่ม read-only data/budget preflight ที่ fail closed
- `apps/core/native/test_train_torch.py`, `apps/core/native/test_model.py`, `apps/core/native/test_coding_evaluation.py`: เพิ่ม regression tests
- `docs/CODING_LEARNABILITY_HANDOFF.md`: บันทึกหลักฐานและ governance state

## Validation

- Focused regression tests: **6 passed**
- Error diagnostics ของไฟล์ Python ที่แก้: **ไม่มี error**
- Preflight ปัจจุบัน: **FAIL** ตามจำนวนข้อมูลและ missing support files; parameter budget: **PASS** ที่ vocab=1,000
- Training / push / merge / deploy: **ไม่ได้ดำเนินการ**