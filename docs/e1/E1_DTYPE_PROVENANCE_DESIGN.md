# ZYRQUEN E1 dtype provenance design

สถานะ: **DESIGN ONLY / READ-ONLY / TRAINING NOT RUN**. ระบบนี้กำหนดวิธีตรวจสอบ dtype ของ Champion checkpoint แบบย้อนกลับได้. ห้ามแก้ checkpoint เดิม, ห้ามเติม metadata ย้อนหลัง และห้ามอนุมาน dtype จาก Python `float` ที่อ่านจาก JSON.

## 1. ปัญหาที่ระบบต้องแก้

Champion checkpoint แบบ legacy JSON/GZIP มีค่า parameter ที่ deserialize เป็น Python float. ผลนี้ยืนยันชนิดข้อมูลในไฟล์ JSON ที่อ่านได้ แต่ไม่ยืนยัน original tensor dtype ตอน serialize. ค่า `float` ใน JSONอาจมาจาก `torch.float32`, `torch.float64` หรือ dtype อื่นที่ถูกแปลงก่อน serialization.

ดังนั้น `checkpoint_tensor_parameter_count=24,024`, key coverage, shape และ finite values ผ่านแล้ว แต่ `original_dtype=UNVERIFIED` ยังคงเป็นสถานะที่ถูกต้องจนกว่าจะมีหลักฐานผูกกับ checkpoint bytes เดียวกัน.

## 2. สถานะที่ระบบต้องรองรับ

ใช้สถานะสามระดับ:

- `VERIFIED`: มีหลักฐาน dtype ที่ผูกกับ checkpoint SHA-256 เดียวกัน และตรวจซ้ำได้.
- `UNVERIFIED`: มี checkpoint และโครงสร้างผ่าน แต่ยังไม่มีหลักฐาน dtype ที่ผูกกับ bytes เดียวกัน.
- `BLOCKED`: ไม่พบ checkpoint, SHA mismatch, evidence ขัดกัน, metadata ไม่สมบูรณ์ หรือ dtype ที่อ้างไม่ตรงกับ tensor serialization.

ห้ามเปลี่ยน `UNVERIFIED` เป็น `VERIFIED` เพียงเพราะ source config ตั้ง `dtype=torch.float32` หรือเพราะ Python JSON parserคืน `float`.

## 3. ลำดับความน่าเชื่อถือของหลักฐาน

### ระดับ A — serialization evidence ของ checkpoint เดียวกัน

หลักฐานที่ยอมรับสูงสุดคือ dtype metadata ที่อยู่ใน checkpoint payload เดียวกัน หรือ sidecar ที่ถูกสร้างพร้อม checkpointและมี cryptographic binding กับ checkpoint bytes. ตัวอย่างที่ยอมรับ:

- PyTorch tensor state ที่มี `tensor.dtype` ก่อน save.
- safetensors header ที่ประกาศ dtype ต่อ tensor.
- checkpoint manifest ที่บันทึก `checkpoint_sha256`, tensor keys, shapes และ dtypeต่อ tensor.
- signed/append-only serializer log ที่ผูก `checkpoint_sha256` และ serialization code version.

ต้องยืนยันว่า metadataอ้าง SHA-256 ของไฟล์ที่ตรวจจริง ไม่ใช่เพียงชื่อไฟล์หรือ step number.

### ระดับ B — runtime capture ระหว่างการสร้าง checkpoint

หากไม่มี dtype ใน legacy JSON ให้ค้นหา log หรือ artifact ที่สร้างใน run เดียวกัน โดยต้องมี:

- checkpoint SHA-256 ตรงกับไฟล์ปัจจุบัน
- global step ตรงกับ checkpoint
- model config และ source commit
- dtype ของทุก parameter group หรือ policy ที่พิสูจน์ว่าใช้ dtype เดียวกัน
- serializer version และ timestamp ที่ไม่ขัดกัน

training log ที่ระบุเพียง `backend=pure`, `device=cuda` หรือ `parameter_count` ไม่พอสำหรับยืนยัน dtype.

### ระดับ C — source/config corroboration

Source config ใช้ยืนยัน intended dtype หรือ default dtype ได้เท่านั้น. ไม่ใช้ยืนยัน original tensor dtype หากไม่มีการผูกกับ checkpoint SHA. หลักฐานระดับนี้จึงเป็น `CORROBORATING`, ไม่ใช่ `VERIFIED` โดยลำพัง.

### ระดับ D — numeric inference

การดู Python type, decimal precision, ค่า finite หรือจำนวน byte ที่คาดจาก parameter count ไม่ใช่หลักฐาน provenance. ระดับนี้ห้ามใช้ปลดล็อก.

## 4. Provenance bundle ที่ต้องสร้างแบบไม่แก้ checkpoint

สร้าง sidecar ใหม่ในโฟลเดอร์ audit แยกจาก checkpoint:

```text
checkpoint_dtype_audit/
├── dtype_provenance_report.json
├── source_evidence.json
├── serialization_evidence.json
├── runtime_log_evidence.json
├── tensor_audit.json
└── sha256_manifest.json
```

Sidecar ต้องไม่ถูกเขียนเข้าไปใน checkpoint และต้องไม่เขียนทับไฟล์เดิม. ตัวอย่าง report schema:

```json
{
  "schema": "zyrquen.e1.dtype_provenance.v1",
  "checkpoint": {
    "path": "<path used for audit>",
    "sha256": "c290043bdf44b6d302707ade4214d1e6604dfb22e31dac0915815f85605ec91c",
    "global_step": 110056,
    "read_only": true
  },
  "dtype_result": {
    "status": "VERIFIED|UNVERIFIED|BLOCKED",
    "model_dtype": "float32|float16|bfloat16|mixed|unknown",
    "per_tensor": {},
    "evidence_level": "A|B|C|D|NONE",
    "confidence": "verified|corroborated|unknown"
  },
  "checks": {
    "sha256_match": true,
    "keys_match": true,
    "shapes_match": true,
    "finite_values": true,
    "dtype_metadata_present": false,
    "dtype_evidence_sha_bound": false,
    "contradictions": []
  },
  "source": {
    "commit": "<source commit>",
    "source_hashes": {},
    "audit_tool_version": "<commit or hash>"
  },
  "decision": {
    "training_gate": "BLOCKED",
    "reason": "dtype evidence is not bound to checkpoint SHA"
  }
}
```

`confidence=corroborated` ห้ามใช้เป็น `training_gate=PASS`. หาก dtype ยังไม่ผูก SHA ให้คง `UNVERIFIED/BLOCKED`.

## 5. Audit algorithm

1. เปิดไฟล์ checkpoint ในโหมด read-only.
2. คำนวณ SHA-256 จาก bytes จริงและหยุดหากไม่ตรง expected SHA.
3. ตรวจ root schema, parameter keys, shapes, parameter count และ finite values.
4. ค้นหา dtype field ใน payload เช่น tensor metadata, `dtype`, `parameter_dtype`, `model_dtype` และ serializer metadata.
5. ตรวจ sidecar/manifest ที่อ้าง checkpoint SHA เดียวกัน.
6. ตรวจ runtime log ที่มี checkpoint SHA, step, source commit, serializer version และ dtype.
7. ตรวจ source config เพื่อบันทึก intended/default dtypeเป็น corroborating evidence.
8. เปรียบเทียบหลักฐานทั้งหมดและสร้าง contradiction list.
9. ตัดสินตาม decision matrix ด้านล่าง.
10. เขียน report ใหม่ใน audit directory เท่านั้น. ห้ามแก้ checkpoint.

## 6. Decision matrix

| Condition | Dtype status | Training gate |
|---|---|---|
| Checkpoint payload/format มี dtype ต่อ tensor และ SHA ตรง | VERIFIED | สามารถพิจารณาปลด dtype blocker หลัง blockers อื่นผ่าน |
| Sidecar serializer record มี dtype ต่อ tensor, checkpoint SHA ตรง, log/source ตรงกัน | VERIFIED | สามารถพิจารณาปลด dtype blocker |
| Run log ระบุ dtype แต่ไม่มี checkpoint SHA หรือ serializer binding | UNVERIFIED | BLOCKED |
| Source configระบุ default dtype แต่ไม่มี runtime/serialization evidence | UNVERIFIED | BLOCKED |
| JSON valuesเป็น Python float แต่ไม่มี dtype metadata | UNVERIFIED | BLOCKED |
| Evidence หลายแหล่งขัดกัน | BLOCKED | BLOCKED |
| Checkpoint SHA mismatch หรือไฟล์ไม่พบ | BLOCKED | BLOCKED |

## 7. กฎสำหรับ legacy JSON checkpoint ปัจจุบัน

สำหรับ Champion `c290043bdf44b6d302707ade4214d1e6604dfb22e31dac0915815f85605ec91c`:

- SHA audit: `PASS`
- Tensor root: `params`
- Tensor count: `24,024`
- Keys/shapes: `PASS` จาก detailed audit
- Finite values: `PASS`
- JSON numeric representation: float
- Original tensor dtype: `UNVERIFIED` จนกว่าจะพบ provenance ระดับ A หรือ B ที่ผูก SHA เดียวกัน

ถ้าไม่มี evidence ระดับ A/B ต้องบันทึกว่า dtype provenance ปลดไม่ได้จากไฟล์ JSON นี้เพียงอย่างเดียว. การแปลง legacy JSON เป็น `.pt` หรือการสร้าง sidecar ใหม่จะไม่ทำให้ original dtype กลายเป็น verified.

## 8. หลักฐานที่ควรค้นหาแบบ read-only

ค้นหาเฉพาะ artifact ที่มีอยู่แล้ว:

- checkpoint save log ที่บันทึก dtypeก่อน serialize
- `checkpoint_manifest.json`, `provenance.json`, `run_manifest.json` หรือ serializer audit
- `.pt`, `.safetensors` หรือ binary source artifact ของ step เดียวกันที่ SHA/provenance เชื่อมโยงได้
- Colab stdout ที่พิมพ์ dtypeและ checkpoint SHAใน run เดียวกัน
- training configuration ที่บันทึก dtype พร้อม source commitและ checkpoint hash
- signed evidence bundle ที่มี tensor dtype table

ไฟล์ที่พบแต่ไม่มี checkpoint SHA, step binding หรือ serializer context ให้จัดเป็น corroborating evidenceเท่านั้น.

## 9. สิ่งที่ไม่ถือเป็นหลักฐาน

ห้ามใช้สิ่งต่อไปนี้ปลดล็อก:

- `type(value) is float` หลัง `json.load`
- parameter count, shape หรือ finite valuesเพียงอย่างเดียว
- default dtype ใน model constructor
- ชื่อไฟล์หรือโฟลเดอร์ที่มีคำว่า CUDA/FP32
- ขนาดไฟล์ที่ใกล้เคียงการคำนวณ FP32
- การโหลด JSON แล้วแปลงเป็น `torch.float32` ใน audit script
- การสร้าง metadata sidecar หลังเหตุการณ์โดยไม่มี source evidence
- การรัน training ใหม่เพื่อทำให้ checkpoint เดิมมี dtype metadata

## 10. Acceptance gate เพื่อปิด dtype blocker

dtype blocker จะเปลี่ยนเป็น `PASS` ได้เมื่อมีเงื่อนไขครบ:

1. ตรวจ checkpoint SHA-256 จาก bytesจริง.
2. มี dtype evidence ระดับ A หรือ B.
3. Evidence อ้าง checkpoint SHA เดียวกันและ global stepตรง.
4. Tensor keys/shapes/parameter countตรงกับ model config.
5. ไม่มี finite-value failure หรือ contradiction.
6. บันทึก per-tensor dtype หรือพิสูจน์ policy ที่ครอบคลุมทุก tensor.
7. เก็บ audit report และ hashesของ evidence files.
8. ยืนยันว่าไม่แก้ checkpoint เดิม.

การผ่าน dtype gate เพียงอย่างเดียวไม่ใช่ Tier-2 approval. ยังต้องผ่าน multi-file dataset, leakage-free splits, training contract และ evaluator gates.

## 11. ผลลัพธ์ที่ต้องรายงาน

```text
CHECKPOINT_SHA: PASS|FAIL
TENSOR_STRUCTURE: PASS|FAIL
TENSOR_VALUES: PASS|FAIL
DTYPE_METADATA: PRESENT|ABSENT
DTYPE_EVIDENCE_LEVEL: A|B|C|D|NONE
DTYPE_SHA_BOUND: PASS|FAIL
DTYPE_STATUS: VERIFIED|UNVERIFIED|BLOCKED
TRAINING_GATE: BLOCKED|READY_FOR_TIER2_REVIEW
CHECKPOINT_WRITE: NONE
```

รายงานต้องแยก `dtype_status` ออกจาก `training_gate`. แม้ dtype จะ `VERIFIED`, training gateยังต้อง `BLOCKED` หาก dataset, splits, evaluator หรือ approval ยังไม่ผ่าน.

## 12. สถานะปัจจุบัน

จากหลักฐานปัจจุบัน Champion มี SHA, tensor structure, shape, count และ finite valuesผ่าน. Original dtypeยังเป็น `UNVERIFIED` เพราะ JSON legacyไม่มี dtype metadataที่ผูกกับ checkpoint SHA. E1 จึงยังไม่ขอ Tier-2 approval และยังไม่เริ่ม training.
