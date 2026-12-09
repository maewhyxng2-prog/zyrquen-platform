# ZYRQUEN E1 consolidated readiness report

สถานะรวม: **E1 SPECIFICATION V3 READY FOR REVIEW / OVERALL BLOCKED / TRAINING NOT RUN**.

การตรวจทั้งหมดจนถึงฉบับนี้เป็น read-only. ไม่มีการเรียก training, `backward()`, optimizer step, GPU execution, checkpoint write, dataset mutation หรือ Git operation.

## 1. สถานะที่ยืนยันแล้ว

Champion Step 110056 ถูกตรวจด้วย SHA-256 ที่กำหนด:

```text
c290043bdf44b6d302707ade4214d1e6604dfb22e31dac0915815f85605ec91c
```

ผล detailed structure audit ของ checkpoint ที่อยู่ใน runtime มีดังนี้:

- SHA-256: `PASS`
- Tensor root: `params`
- Expected tensor containers: 21
- Audited tensor containers: 21/21
- Missing tensor paths: 0
- Unexpected top-level keys: 0
- Parameter count: 24,024 / 24,024
- Shape validation: `PASS` ทุก tensor
- Finite values: `PASS`
- Non-finite values: 0
- Numeric representationใน JSON: float 24,024 ค่า
- Original tensor dtype: `UNVERIFIED`
- Checkpoint write: `NONE`
- Training: `NOT RUN`

`float` ใน JSON ยืนยันเพียงชนิดตัวเลขที่ deserialize ได้. ไม่ยืนยันว่า tensor ต้นฉบับเป็น `torch.float32`, `torch.float16` หรือ dtype อื่น. ห้ามอนุมาน dtype และห้ามสร้าง metadata ย้อนหลัง.

Champion tensor audit จึงผ่านด้าน SHA, key coverage, shapes, parameter count และ finite values แต่ยังไม่ผ่าน dtype provenance.

## 2. Parameter audit ที่ตรง implementation จริง

V2 model มี tensors ต่อ layer ได้แก่ `norm1.gamma`, `wq`, `wk`, `wv`, `wo`, `norm2.gamma`, `w_gate`, `w_up` และ `w_down`. FFN มีสาม matrices. Model ยังมี `tok_emb`, `final_gamma` และ `lm_head_w`.

สูตรที่ตรงกับ `model.named_parameters()` คือ:

```text
P = 2*V*D + D + L*(2*D + 4*D^2 + 3*D*F)
```

โดย `V=258`, `D=d_model`, `H=n_heads`, `L=n_layers`, `F=d_ff`.

| Arm | D | H | L | F | Source formula | Model named parameters |
|---|---:|---:|---:|---:|---:|---:|
| C24 reference | 24 | 2 | 2 | 48 | 24,024 | 24,024 |
| C96 | 14 | 7 | 10 | 192 | 95,998 | 95,998 |
| C256 | 36 | 2 | 3 | 684 | 255,996 | 255,996 |

ค่าของ C96 และ C256 ใกล้ nominal target ตามข้อจำกัด integer. ห้ามเติม parameter เพื่อให้ได้ 96,000 หรือ 256,000.

E1 นี้เป็น **multi-factor capacity-family comparison**. C24 → C96 → C256 เปลี่ยน width, depth และ FFN dimensionพร้อมกัน. ผลจึงเปรียบเทียบ configuration families ภายใต้ budget เดียวกัน ไม่ใช่การแยกสาเหตุของ width หรือ depth.

## 3. ผลตรวจ dataset ที่มีอยู่

`train_scaled_coding_repair.jsonl` มี 53 recordsและ 4,001 UTF-8 byte tokensรวม EOS. มี 40 coding completionsที่ parse/compile ได้โดยตรง. มี repair records 13 รายการที่ parse ได้หลังแยก metadata header. Exact duplicate ภายใน train เป็นศูนย์.

มี code ซ้ำ 21 recordsกับ `diverse_clean_train.jsonl` และ 21 recordsกับ `coding_completion_pairs.jsonl`. ไฟล์ที่ overlap ห้ามใช้เป็น unseen, hidden หรือ regression evaluation.

`val_scaled_coding_repair.jsonl` มี 4 recordsและ 435 tokens. ชุดนี้เล็กเกินไปสำหรับใช้สรุป generalization ของ repository repair.

`train_multifile_repo_repair.jsonl` ยังไม่พบใน runtime. สถานะคือ `NOT FOUND / UNVERIFIED`, ไม่ใช่ zero records. จึงยังไม่มี multi-file dataset ที่ผ่าน acceptance gate.

## 4. Multi-file dataset acceptance criteria

Record ต้องสร้าง multi-file workspace ได้จริงและต้องมีอย่างน้อย:

- schema version และ immutable `record_id`
- `repository_id`, source commit, provenance และ source archive SHA-256
- split label และ bug/task ID
- baseline workspace ที่มี relative POSIX paths, UTF-8 content และ SHA-256 ต่อไฟล์
- target file, qualified symbol และ expected signature
- bug class และ prompt ที่ modelเห็น
- reference patch และ expected workspace พร้อม SHA-256
- public tests และ hidden-test bundle ID/hash
- baseline/reference parse/compile status
- target-function requirement

ห้ามมี absolute paths, `..`, symlink ออกนอก workspace, secrets, tokens, credentials หรือ private keys. Reference patch ต้อง apply ได้และ reference state ต้อง compile ได้. Public testsของ referenceต้องผ่าน.

Dataset manifest ต้องผูก exact JSONL SHA-256, source snapshot hash, tokenizer contract, split file hashes, record counts, leakage report hash, audit version, provenance และจำนวน synthetic records. ข้อมูล synthetic ต้องติดป้ายและแยก track; ห้ามเติม synthetic data แล้วรายงานเป็น real corpus.

## 5. Leakage-free split structure

ต้องมีห้า split: `train`, `validation`, `unseen`, `hidden` และ `regression`.

ห้ามแยก repository เดียวกัน, commit lineage เดียวกัน, clone bug เดียวกัน, dependency lineage เดียวกัน หรือ canonical workspace lineage เดียวกันข้าม split. Trainใช้สำหรับ optimizer updatesเท่านั้น. Validationใช้ตาม protocolที่ freezeก่อน run. Unseenใช้ตรวจ generalization. Hiddenใช้ final independent verification. Regressionใช้ตรวจการไม่ถดถอยเทียบ Champion และ historical anchors.

Leakage audit ต้องตรวจ exact record hash, normalized whitespace, normalized AST/code, function and qualified symbol, signature, prompt substring, repository identity, commit ancestry, workspace/file hashes, dependency graph, reference patch, test assertions, expected outputs, file-path templates, error signatures และ replay/checkpoint metadata.

ต้องมี zero unauthorized overlap. Hidden tests, reference patches, assertions และ regression data ห้ามอยู่ใน train, prompt, reference solution หรือ replay buffer. หาก split ใดหายหรือ manifest/hash ไม่ตรง ให้ผล `BLOCKED`.

## 6. Fixed training contract ก่อน run

ทุก armต้องใช้ tokenizer เดียวกัน: UTF-8 bytes 0–255, `PAD=256`, `EOS=257`, vocabulary 258. ใช้ causal next-byte cross-entropy และ `IGNORE_INDEX=-100`.

ต้อง freeze seed set, initialization, data order, batch size, gradient accumulation, optimizer, LR schedule, replay policy, consolidation coefficient, max sequence length และ window policy. ใช้ seed เดียวกันทุก armและประกาศอย่างน้อย 3 seedsสำหรับ replicate.

ต้องกำหนดทั้ง optimizer-step cap และ valid-target-token cap. รายงานจำนวน valid target tokensจริงต่อ arm. การหยุดเมื่อถึง cap ใดก่อนต้องบันทึกเหตุผล.

Source `_encode_batch()` มี `[:max_len]`. หากใช้ window/chunkingต้องประกาศ stride, overlap และ token accounting. การตัดข้อมูลโดยไม่บันทึกไม่ผ่าน long-sequence policy.

## 7. Evaluation and attribution gates

แยกผล `native` และ `tool-assisted` อย่างเด็ดขาด. Nativeรับเฉพาะ codeที่ model decodeเอง. Tool-assistedรวม structural decoder, patch helper หรือ rule-based repairและห้ามรวม scoreเข้ากับ native.

ต้องบันทึกผลแยกต่อ candidate สำหรับ AST parse, compile, target function presence, signature compatibility, body completeness, patch application, public tests, hidden tests และ regression tests. `ast_valid=True` ไม่ใช่ repair success.

Patch evaluatorต้องตรวจ workspace isolation, path safety, exact file set และ apply status. Hidden testsต้องอยู่ใน independent bundleและรันใน isolated subprocessพร้อม timeout. Regression comparisonต้องมี Champion reference, manifest และ raw evidence.

## 8. Blockers ก่อน Tier-2 approval

1. **Original tensor dtype provenance — BLOCKED**: JSON checkpointไม่มี dtype metadata. ต้องมีหลักฐานจาก serialization metadata, training log หรือ checkpoint formatที่เก็บ dtypeจริง.
2. **Multi-file dataset — BLOCKED**: ยังไม่มีไฟล์จริงพร้อม schema, provenance, record counts และ SHA-256.
3. **Leakage-free splits — BLOCKED**: ยังไม่มี train/validation/unseen/hidden/regression manifestsและ zero-leakage report.
4. **Training contract — NOT FROZEN**: ยังต้อง freeze seeds, token budget, batch, accumulation, optimizer, schedule และ window policy.
5. **Evaluator target-function gate — NOT VERIFIED**: ต้องตรวจ target presence, signature, body completeness, patch application และ attribution.
6. **Hidden-test provenance — NOT VERIFIED**: ต้องยืนยัน hidden testsแยกจาก train, prompt, reference solution และ replay.
7. **Tier-2 approval — NOT APPROVED**: ยังห้ามเริ่ม training หรือ GPU.

## 9. Checklist ปิด blocker

- [ ] ตรวจ dtype provenance จากหลักฐานจริงโดยไม่แก้ Champion checkpoint
- [ ] ได้ `train_multifile_repo_repair.jsonl` และ manifest/hash
- [ ] ตรวจ schema และ workspace reconstruction ทุก record
- [ ] ตรวจ reference patch apply, compile และ public tests
- [ ] สร้าง split manifests ครบห้าชุด
- [ ] รัน exact/normalized/repository/dependency/test leakage audit
- [ ] ยืนยัน hidden-test isolation
- [ ] Freeze training contract และ valid-token budget
- [ ] Verify native/tool-assisted evaluator และ target-function gate
- [ ] รวม evidence packet และขอ Tier-2 approval

สถานะสุดท้ายของเอกสารนี้: **E1 CONSOLIDATED / READY FOR REVIEW / OVERALL BLOCKED / TRAINING NOT RUN / GPU NOT RUN / CHECKPOINT WRITE NONE / GIT NONE**.

## References

[1]: [/home/ubuntu/zyrquen_coding_pipeline/recovery-import/extracted/content/zyrquen-platform/python_core/v2/zyrquen_v2_pure.py] "V2 model implementation and parameter tensors"

[2]: [/home/ubuntu/zyrquen_coding_pipeline/recovery-import/extracted/content/zyrquen-platform/python_core/v2/zyrquen_v2_trainer.py] "V2 tokenizer and causal objective"

[3]: [/home/ubuntu/zyrquen_coding_pipeline/recovery-import/extracted/content/zyrquen-platform/resume_10056/CANDIDATE_DATASETS/train_scaled_coding_repair.jsonl] "Read-only scaled coding dataset"

[4]: [/home/ubuntu/zyrquen_coding_pipeline/recovery-import/extracted/content/zyrquen-platform/resume_10056/EXPERIMENT_LOGS/training_log.jsonl] "Historical runtime estimate log"
