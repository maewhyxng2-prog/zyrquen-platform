# ZYRQUEN E1 Multi-file dataset และ leakage-free split design

สถานะ: **DESIGN ONLY / PREPARATION ONLY**. เอกสารนี้กำหนดโครงสร้างและกฎสำหรับเตรียมข้อมูล E1 แต่ยังไม่สร้าง แก้ หรือแบ่ง dataset จริง และยังไม่เริ่ม training.

## 1. เป้าหมายของ dataset

หนึ่ง record แทนหนึ่ง coding-repair task ที่ต้องแก้ repository workspace ซึ่งมีอย่างน้อยสองไฟล์ที่เกี่ยวข้องกัน หรือมีไฟล์เป้าหมายหนึ่งไฟล์และไฟล์ dependency/test อีกอย่างน้อยหนึ่งไฟล์. Record ต้องทำให้ evaluator สร้าง workspace เดิม, ใช้ patch, และรันการตรวจได้แบบ deterministic.

หน่วยที่ใช้แบ่ง split คือ **repository lineage และ task family** ไม่ใช่บรรทัด JSONL. ห้ามนำ task จาก repository เดียวกันไปอยู่คนละ split แม้จะเป็นคนละ bug.

## 2. โครงสร้างไฟล์ที่เสนอ

```text
zyrquen_e1_multifile_dataset_v1/
├── dataset_manifest.json
├── train.jsonl
├── validation.jsonl
├── unseen.jsonl
├── hidden.jsonl
├── regression.jsonl
├── artifacts/
│   ├── workspaces/<record_id>/baseline/<relative files>
│   ├── workspaces/<record_id>/expected/<relative files>
│   ├── patches/<record_id>.diff
│   ├── public_tests/<record_id>.json
│   └── hidden_tests/<hidden_bundle_id>.tar.zst
├── audits/
│   ├── schema_audit.json
│   ├── workspace_audit.json
│   ├── leakage_audit.json
│   ├── test_isolation_audit.json
│   └── sha256_manifest.json
└── README_PROVENANCE.md
```

`hidden_tests` ต้องอยู่ใน artifact ที่ training process อ่านไม่ได้. ระหว่าง evaluation ให้ harness เปิดใช้เฉพาะตาม bundle ID และ hash; ห้ามใส่เนื้อหา hidden test ใน JSONL record.

## 3. Record schema

ใช้หนึ่ง JSON object ต่อหนึ่ง task ใน JSONL. ตัวอย่าง schema เชิงตรรกะ:

```json
{
  "schema": "zyrquen.e1.multifile_repair.v1",
  "record_id": "train_repo_000001",
  "split": "train",
  "lineage": {
    "repository_id": "repo_0042",
    "source_commit": "<immutable commit sha>",
    "source_snapshot_sha256": "<sha256>",
    "repository_family_id": "family_0042",
    "dependency_component_ids": ["component_0042_a"]
  },
  "task": {
    "task_id": "repo_0042_bug_0007",
    "language": "python",
    "bug_class": "missing_import",
    "prompt": "<model-visible task description>",
    "target_symbols": [
      {
        "path": "pkg/parser.py",
        "qualified_name": "parse_slug",
        "signature": "parse_slug(text: str) -> str"
      }
    ],
    "allowed_modified_paths": ["pkg/parser.py"]
  },
  "baseline": {
    "workspace_artifact": "artifacts/workspaces/train_repo_000001/baseline",
    "files": [
      {
        "path": "pkg/parser.py",
        "sha256": "<sha256>",
        "role": "target"
      },
      {
        "path": "pkg/constants.py",
        "sha256": "<sha256>",
        "role": "dependency"
      },
      {
        "path": "tests/test_parser_public.py",
        "sha256": "<sha256>",
        "role": "public_test"
      }
    ],
    "workspace_manifest_sha256": "<sha256>"
  },
  "reference": {
    "patch_artifact": "artifacts/patches/train_repo_000001.diff",
    "patch_sha256": "<sha256>",
    "expected_workspace_artifact": "artifacts/workspaces/train_repo_000001/expected",
    "expected_workspace_manifest_sha256": "<sha256>"
  },
  "evaluation": {
    "public_test_artifact": "artifacts/public_tests/train_repo_000001.json",
    "hidden_bundle_id": "hidden_bundle_001",
    "hidden_bundle_sha256": "<sha256>",
    "regression_group": "python_parser_regression_a"
  },
  "quality": {
    "baseline_parse": "PASS",
    "reference_parse": "PASS",
    "reference_compile": "PASS",
    "reference_patch_apply": "PASS",
    "reference_public_tests": "PASS",
    "target_function_required": true
  }
}
```

Record ต้องมี relative POSIX paths เท่านั้น. ไม่อนุญาต `..`, absolute path, symlink ออกนอก workspace, executable ที่ไม่จำเป็น, credential, token, private key หรือข้อมูลลับ.

## 4. Canonical workspace และ hash

สร้าง canonical workspace manifest โดยเรียง path แบบ lexicographic และเก็บ `path`, `role`, `size_bytes`, `content_sha256`, `mode` ที่อนุญาต และ encoding. คำนวณ hash จาก canonical UTF-8 JSON ที่มี separators คงที่.

ต้องคำนวณ hash แยกสำหรับ:

- raw JSONL bytes ของแต่ละ split
- baseline workspace manifest
- expected workspace manifest
- reference patch bytes
- public-test artifact
- hidden-test bundle
- source snapshot
- รวม dataset manifest

ห้ามคำนวณ hash จากชื่อไฟล์, จำนวน record หรือข้อมูลที่ serialize ใหม่หลังรายงานผล. Manifest ต้องชี้ไปยัง bytes ที่ใช้จริงใน run.

## 5. Split definitions

### Train
ใช้สำหรับ optimizer updates และ replay ที่อนุญาต. ห้ามมี reference patch, hidden test หรือ regression anchor ของ split อื่น.

### Validation
ใช้สำหรับ protocol ที่ประกาศล่วงหน้า เช่น progress check หรือ model selection ตามจำนวนครั้งที่จำกัด. ห้ามนำ validation task กลับเข้า train หรือ replay.

### Unseen
ใช้ตรวจ generalization. ต้องแยก repository lineage, target task family หรือ combination ตาม claim ที่ต้องการวัด. ห้ามใช้ unseen เพื่อตัดสินใจแก้ hyperparameter หลังเห็นผล.

### Hidden
ใช้ final independent verification. JSONL ไม่ควรมี test body หรือ reference answer ที่ทำให้ training processอ่านได้. Harness ต้องตรวจ bundle ID และ SHA แล้วรันใน isolated process.

### Regression
ใช้ตรวจว่า capacity arm ไม่ทำให้ความสามารถเดิมลดลง. ต้องล็อก task IDs, reference outputs และ test versions ก่อนเริ่ม run.

## 6. กฎการแบ่งข้อมูล

1. แบ่งตาม `repository_id` ก่อน แล้วจึงแบ่ง task ภายในกลุ่มที่อนุญาตให้อยู่ split เดียวกัน.
2. `source_commit`, parent lineage, fork lineage และ source snapshot ที่เท่ากันหรือใกล้เคียงต้องอยู่ split เดียวกัน.
3. Repository ที่เป็น clone, template copy หรือ generated derivative ของ repository อื่นต้องใช้ `repository_family_id` เดียวกันและอยู่ split เดียวกัน.
4. Bug ที่สร้างจาก baseline เดียวกันต้องอยู่ split เดียวกัน แม้ชื่อ task ต่างกัน.
5. Dependency component ที่มี source hash เดียวกันต้องไม่ข้าม split.
6. Patch ที่เป็น normalized-equivalent หรือมี diff signature เดียวกันต้องไม่ข้าม train ไป evaluation.
7. Test suite ที่ใช้ assertion หรือ expected output ชุดเดียวกันต้องไม่ข้าม split.
8. หาก task ใช้ target symbol เดียวกันและ protocol ต้องการ unseen symbol isolation ให้ symbol อยู่ split เดียวกัน.
9. ห้ามสุ่มบรรทัดเพื่อสร้าง split หลังจากเขียน JSONL แล้ว.
10. หาก lineage ไม่ชัดเจน ให้จัดเป็น `BLOCKED_UNKNOWN_LINEAGE` ไม่จัดเข้าฝั่ง train.

## 7. Leakage audit

### 7.1 Exact overlap
ตรวจ SHA-256 ของ raw record, baseline file, expected file, patch, prompt และ test artifact ข้ามทุกคู่ split. Train กับ validation/unseen/hidden/regression ต้องไม่มี unauthorized overlap.

### 7.2 Normalized code overlap
ตรวจหลัง normalize line ending, trailing whitespace, indentation representation และ AST dump. สำหรับ Python ให้ตรวจทั้ง full module, function body, target signature และ dependency module.

### 7.3 Lineage overlap
ตรวจ `repository_id`, `repository_family_id`, source commit ancestry, source snapshot hash, file hash, dependency graph และ workspace manifest hash.

### 7.4 Semantic task overlap
ตรวจ bug class, target qualified name, signature, prompt n-gram, error message, file-path template และ normalized patch pattern. อนุญาต overlap ของ bug class ได้ถ้าเป็นการวัด in-distribution validation แต่ต้องประกาศใน manifest.

### 7.5 Test and answer leakage
ตรวจ reference patch, expected output, assertion text, public test body, hidden bundle metadata, test names และ replay samples. Hidden test bodyต้องไม่อยู่ใน train, prompt, reference solution, checkpoint metadata หรือ logs ที่ training processอ่านได้.

### 7.6 Checkpoint/replay leakage
ตรวจ replay buffer, training logs, cached generations และ checkpoint metadata. ห้ามนำ validation, unseen, hidden หรือ regression record เข้า replay.

## 8. Acceptance thresholds

Dataset ผ่าน preliminary acceptance เมื่อ:

- JSONL ทุกบรรทัด parse ได้และ schema versionตรง.
- ทุก record reconstruct workspaceได้.
- ทุก pathปลอดภัยและทุก contentมี hash.
- Reference patch apply ได้.
- Reference workspace parse/compile ได้.
- Public tests ของ reference ผ่าน.
- Target function และ signatureตรวจได้.
- Manifest counts และ hashesตรงกับไฟล์จริง.
- Leakage auditไม่มี unauthorized overlap.
- Hidden test bundleแยกจาก training access.
- ไม่มี secretsหรือ private keys.

Dataset จะเป็น `E1_APPROVAL_READY` ต่อเมื่อ preliminary acceptance ผ่านพร้อมกับมี split manifests, audit report, source provenance, tokenizer/objective contract และ reproducibility packet ครบ. การผ่าน dataset gate ไม่ใช่ Tier-2 approval.

## 9. Leakage audit output schema

```json
{
  "schema": "zyrquen.e1.leakage_audit.v1",
  "dataset_manifest_sha256": "<sha256>",
  "audit_version": "<commit sha>",
  "status": "PASS|BLOCKED",
  "checks": {
    "exact_record_overlap": {"count": 0, "status": "PASS"},
    "normalized_code_overlap": {"count": 0, "status": "PASS"},
    "repository_lineage_overlap": {"count": 0, "status": "PASS"},
    "dependency_overlap": {"count": 0, "status": "PASS"},
    "patch_overlap": {"count": 0, "status": "PASS"},
    "test_content_overlap": {"count": 0, "status": "PASS"},
    "prompt_overlap": {"count": 0, "status": "PASS"},
    "replay_overlap": {"count": 0, "status": "PASS"}
  },
  "blocking_findings": [],
  "audited_split_counts": {},
  "report_sha256": "<sha256>"
}
```

ค่า `count=0` ต้องมาจากการรัน audit บนไฟล์จริง. ห้ามใส่ค่า placeholder แล้วรายงานเป็น PASS.

## 10. E1 preflight sequence

1. Freeze schema, tokenizer, objective และ split policy.
2. รับ source artifacts และตรวจ provenance.
3. สร้างหรือรับ JSONL ตาม schema โดยไม่ปะปนกับ hidden tests.
4. ตรวจ JSONL, workspace reconstruction, patch application และ reference tests.
5. สร้าง canonical manifests และ SHA-256.
6. แบ่งตาม repository lineage และ task family.
7. รัน leakage audit ทุกประเภท.
8. ตรวจ hidden-test isolation และ replay exclusion.
9. สร้าง approval packet.
10. หยุดที่ `READY_FOR_TIER2_REVIEW`; ห้าม training จนมี Tier-2 approval ที่ valid และ unused.

## 11. สถานะปัจจุบัน

จากหลักฐานที่ตรวจแล้ว `train_scaled_coding_repair.jsonl` เป็น single-code/repair corpus ขนาดเล็ก ไม่ใช่ multi-file repository dataset ที่ผ่าน schema นี้. `train_multifile_repo_repair.jsonl` ยังไม่มีไฟล์จริงใน runtime ที่ตรวจ. ดังนั้น E1 Multi-file dataset gate และ leakage-free split gate ยังเป็น `BLOCKED / NOT READY`.
