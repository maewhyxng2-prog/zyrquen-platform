# Evidence Update 2026-12-24 (append-only; ไม่แก้เอกสารเดิม)

เอกสารนี้เป็นไฟล์ใหม่ ต่อจาก `evidence_miner_v2_ci_run_20261223.md` และ `evidence_800m_lineage_audit_20261222.md` ไม่ได้แก้ทับของเดิม
ที่มาของตัวเลข: ผลลัพธ์ terminal/Colab ที่ผู้ใช้วางในแชท และข้อมูล metadata/เนื้อ JSON ขนาดเล็กที่อ่านผ่าน Drive connector (ไม่ได้อ่านเนื้อ secret ใด ๆ) Claude ไม่ได้รันโค้ดบนเครื่องผู้ใช้เอง

## สถานะสำคัญ

| หัวข้อ | สถานะ |
|---|---|
| Smoke test (โมเดลเล็ก, split_v3) | PASS — EXECUTION ONLY |
| Model capability (ทุกโมเดล) | UNVERIFIED |
| 800M training | NOT RUN |
| Checkpoint epoch 2 (hash) | PASS (ตรวจ hash 3 ครั้ง) |
| Checkpoint epoch 3 (`e7fe319e`) | UNVERIFIED |
| Tier-2 ticket ที่ใช้ได้ | ไม่มี |
| Verified Repair CI | NOT RUN |
| การสำรอง/อัปโหลดเอกสารนี้ไป Drive หรือ GitHub | NOT DONE (ยังไม่ได้ทำ ไม่ได้ push) |

ผลของโมเดลเล็ก (NativeTransformerLM, tool-assisted dataset) ห้ามรวมกับผล native หรือ 800M

## 1. Miner 500 — commit และหลักฐานที่ยืนยันได้

- GitHub Actions run `51255073379` (workflow_dispatch, max_commits=500) บน branch `feature/miner-v2-test-execution-sandbox` สถานะ success
- miner_commit `d81b17e3`, source_head `2b050dd9`
- patch_validation: 357 pairs, SHA_EQUAL 357/357, unique 357 (ผู้ใช้รายงานจาก terminal)
- stage_status เหมือนรอบก่อน: discovery_extraction COMPLETED (ตรวจแค่การมีไฟล์), patch_application COMPLETED (ตรวจแค่การมีไฟล์), test_execution TESTS_PASSED ขอบเขต CONTROLLED_PRINT_SMOKE_ONLY, repair_correctness UNVERIFIED
- probe: แตะ 198 commit; 32 commit แก้ทั้ง src และ test (.py) = ผู้สมัคร (CANDIDATES เท่านั้น ไม่ได้พิสูจน์ว่าเป็น fix); จาก test file 53 ไฟล์ที่เห็น 16 ไฟล์ไม่ใช้ third-party import (คัดกรองรอบแรก)
- Verified Repair harness: ผู้ใช้สร้างไฟล์ 2 ไฟล์และ sha256 ตรง
  - `zyrquen_autonomous_miner/verified_repair.py` sha256 `5ac8aacdce3195e78f78429ab21860e56f45e87b50a04575adca6e2c6e447999`
  - `.github/workflows/miner-v2-verified-repair.yml` sha256 `061ee320fb8d48f381e1ee1ca7fc811529958b076c1027c7bbd8cc83e2bf18e8`
  - commit local `9e4fc4e`; push ถูกปฏิเสธ (non-fast-forward) → ยังไม่มีบน GitHub; CI run: NOT RUN
- ผู้สมัครแรก `0e411f10` เป็น feature commit (governance require_explicit_secret) ไม่ใช่ bug fix และไม่เคยถูกรันผ่าน harness

## 2. 800M Recovery Audit — checkpoint, dataset, SHA-256

- Checkpoint epoch 2: sha256 `aed8f26c853c7d489dccf6bb1c12e3a8b99c9b4c60446b318a22fe6317d1b20b`, ขนาด 6,403,317,071 B; ตรวจ hash 3 ครั้ง (ล่าสุด 24 ธ.ค. 02:54 ไทย "CHECKPOINT HASH VERIFIED")
- Dataset (ชุดเดิมของ epoch 1–3): train 873,024 B sha256 `be4c34cfce3b80a4bcbf79a3b10bf20d3d92aaf825af58399ba2671367d0ea4c`; validation 44,364 B sha256 `012ab5c30fad3b33e9e6a259b381abb898d5d31774134a88446fbd2ac59ee66b`; unseen ไม่ได้ hash (ไม่อยู่ใน view นั้น)
- ไฟล์หลักฐานใน Drive บัญชี Work07 (อ่านเนื้อ JSON ผ่าน connector แล้ว ตรงกับที่ผู้ใช้วาง): `800M_CHECKPOINT_SHA256_VERIFICATION.json` (status VERIFIED, training_started false, source_commit `3813004e58d793a740329b44b0f7ffd4ecff4ce0`), `800M_DATASET_SHA256_VERIFICATION.json` (status VERIFIED, training_started false) และไฟล์ `.sha256` คู่กัน
- บัญชี Drive ที่ Colab ผูกอยู่คือ Work07 (เวลาสร้างไฟล์หลักฐาน 19:54/19:55 UTC ตรงกับที่ผู้ใช้รัน) — ข้อสรุปจากการเทียบเวลา
- พบ `TRAINED_800M_NEW` หลายที่ (Work2, Work0, Work07) เนื้อหาไม่เหมือนกัน
- ความปลอดภัย: โฟลเดอร์ `.zyrquen` ใน Work07 ตั้งเป็น "ทุกคนที่มีลิงก์ดูได้" (ยืนยันจาก permissions) — เปลี่ยนเป็น Restricted และสร้าง approval secret ใหม่: ยังไม่ยืนยันว่าทำแล้ว; ไม่ได้อ่านเนื้อ secret; เคยเห็นรหัสชั่วคราวหนึ่งตัวในแชท สั่งทิ้งแล้ว ไม่ได้ใช้เซ็น ticket ใด ๆ
- ไม่มี Tier-2 ticket ที่ใช้ได้ (`7e358cba…` ใช้แล้ว, `44cda30f…` หมดอายุ)

## 3. Epoch 3 — ข้อค้นพบและสิ่งที่ยังยืนยันไม่ได้

ข้อค้นพบ (อ่านจาก `training_report.json` ใน Work07 โฟลเดอร์ "โฟลเดอร์ไม่มีชื่อ"):
- รายงานระบุ TRAINED, Tesla T4, base_checkpoint_epoch 2, base sha256 `aed8f26c…` (ตรง), completed_epoch 3
- train_sha256 `be4c34cf…`, validation_sha256 `012ab5c3…` (ชุดเดิม)
- checkpoint ผลลัพธ์ sha256 `e7fe319e5ccbfa296558cf807f21d52e71a37458dac249e7e47548b42ef9d0f0`
- history: epoch 1 (ของรัน rerun) train_loss 2.8814, validation_loss 2.7314; unseen_evaluation `NOT_RUN_NO_UNSEEN_SPLIT`
- `approvals.db` ในโฟลเดอร์เดียวกันมีเวลาแก้ไข 2026-12-22 07:26:25 UTC ตรงกับเวลาที่ ticket ถูกใช้ตามที่ผู้ใช้วาง (เนื้อ rows ของ db ไม่ได้ถูกอ่านในรอบนี้)

ยังยืนยันไม่ได้ (UNVERIFIED):
- ไฟล์ `.pt` ของ `e7fe319e` ไม่พบตามชื่อใน Drive ทั้ง 7 บัญชี (ค้นชื่อไฟล์/metadata) โฟลเดอร์ `EPOCH3_RERUN_20261222` ใน Work07 ว่าง; ของ Work0 ค้นไม่เจอไฟล์ข้างใน
- `training_report.json` เป็นรายงานที่รันเองสร้าง ไม่ใช่ HMAC ticket
- validation loss ในรายงาน 2.7314 ใกล้เคียง 2.731 ที่เคยวัดบนไฟล์ validation คนละไฟล์ (a7472a79…, 48,464 B) — เหตุที่ตรงกันอธิบายไม่ได้ ไม่นับเป็นการยืนยัน
- ผลวัดเดิมบนข้อมูล 22 ธ.ค. (train `9301df34…` 945,024 B; unseen `35ff8a99…`): init seed 20261220 VAL 5.677 / UNSEEN 5.701; `e7fe319e` VAL 2.731 / UNSEEN 2.906 — เป็น loss เท่านั้น ไม่ใช่ความสามารถ
- ความพยายาม epoch 4 ด้วย AdamW: OOM ที่ T4 ticket `7e358cba` ถูกใช้ไปโดยไม่เกิดการฝึก; trainer ทางการใช้ SGD
- ข้อสรุปเชิงปฏิบัติ: ไม่ควรฝึกซ้ำจาก `aed8f26c` + `be4c34cf` (เป็น epoch 3 ซ้ำ) ต้องหาและตรวจ hash ไฟล์ `e7fe319e` ก่อน

## 4. Dataset Split — leakage ของ split เดิมและผล split_v3

ปัญหา split เดิม (`data/tool_{train,val,unseen}`):
- `tool_trajectories_v2.jsonl` = 220 แถว = 55 tool × 4 วลี goal (สร้างจาก keyword ของ tool เดียวกัน)
- สคริปต์เดิมกระจายแถวของ tool เดียวกันไปทุก split → ทุก tool อยู่ทั้ง train/val/unseen (110/55/55) input และ observation เหมือนกัน ต่างแค่วลี goal → unseen ไม่ใช่ unseen จริง ผลบน split นี้ใช้ไม่ได้
- ป้ายคำตอบ (tool id) ทับกับแหล่งสร้าง goal (keyword) จึงเดาได้แบบ lookup

split_v3 (แบ่งตาม tool ด้วย hash ของ capability_id, assert ว่า tool ไม่ซ้ำข้าม split — ผ่าน):
- train 120 แถว / 30 tool; val 72 / 18; unseen 28 / 7; รวม 220 แถว / 55 tool
- obs_overlap: train–val 1, train–unseen 0; val–unseen ไม่ได้วัด
- ข้อจำกัด: unseen มีเพียง 7 tool (ตัวอย่างอิสระจริง 7) ผลแกว่งมาก; ป้าย goal ยังมาจาก keyword; ไฟล์ใหม่ใน `data/split_v3/` และ `scripts/collect_tool_trajectories.py` ยังไม่ได้ commit; ไม่ได้แก้ข้อมูลเดิม

manifest sha256 (ของข้อความ .jsonl แต่ละ split):
- train `a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7`
- val `49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e`
- unseen `95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba`

raw output (manifest ที่พิมพ์จากสคริปต์):

```
{"train": {"rows": 120, "tools": 30}, "val": {"rows": 72, "tools": 18}, "unseen": {"rows": 28, "tools": 7},
 "obs_overlap": {"train_val": 1, "train_unseen": 0},
 "label": "tool-assisted, real tool outputs, group-held-out by tool"}
```

(สรุปรูปแบบ; ค่า sha256 เต็มอยู่ด้านบน; ข้อมูลต้นทาง `data/tool_trajectories_v2.jsonl` 220 แถว, 266,590 B)

## 5. Smoke Test — `PASS — EXECUTION ONLY`

- คำสั่ง: `train_neural_model(train.txt, val.txt, unseen.txt, max_seq_len=192, target_vocab_size=1024, epochs=1, allow_cpu=True)` ใน `~/zyrquen-platform` (Termux), timeout 600
- raw output:

```
sec 417.7 ok True status TRAINED
{'initial_train_loss': 7.34, 'initial_val_loss': 7.313, 'initial_test_loss': 7.4251, 'final_train_loss': 3.1749, 'final_val_loss': 4.8545, 'test_loss': 4.3723, 'test_accuracy': 0.3069}
```

ข้อจำกัดในการตีความ:
- โมเดลเล็กแบบ pure python บน CPU, 1 epoch, seed ค่าเริ่มต้น, รันครั้งเดียว, ไม่มี baseline → ยืนยันได้แค่ว่าโค้ดรันจบและ loss ลด
- train 3.17 เทียบ val 4.85 ช่องว่างกว้าง; unseen ต่ำกว่า val เป็นสัญญาณรบกวนจาก 7 tool
- นิยามของ test_accuracy ยังไม่ได้ตรวจ (น่าจะ next-token) ข้อความเป็นแม่แบบซ้ำ ตัวเลขจึงอาจสูงจากรูปแบบข้อความ ไม่ใช่การเลือก tool ถูก
- ไม่ทราบว่ามีการบันทึก checkpoint หรือไม่ (UNVERIFIED)
- Model capability: UNVERIFIED
- ป้าย: tool-assisted dataset, โมเดลเล็ก, loss/accuracy เท่านั้น — ห้ามรวมกับผล native หรือ 800M
- smoke test รอบแรกที่ใช้ split เดิม (รั่ว) ไม่เคยได้ผลกลับมา: NOT RUN (ผลของ split นั้นใช้ไม่ได้อยู่แล้ว)

## งานค้าง / สถานะการสำรอง

- ยังไม่ได้สำรองหรืออัปโหลดเอกสารนี้ไป Drive; ยังไม่ push GitHub (ต้องรอคำสั่งชัดเจนจากผู้ใช้)
- ต้องทำโดยผู้ใช้: ตั้ง `.zyrquen` เป็น Restricted + สร้าง approval secret ใหม่; หาและตรวจ hash ไฟล์ `.pt` ของ `e7fe319e`; ตัดสินใจ data ของ epoch 4; ออก Tier-2 ticket เองเมื่อพร้อม
- ต้องแก้ push ที่ถูกปฏิเสธ (fetch + ดู diff + `git pull --rebase --autostash` ไม่ใช้ `--force`) ก่อนรัน Verified Repair CI

## ภาคผนวก A (2026-12-24 19:18 ไทย) — manifest ต้นฉบับและ sha256 ของไฟล์ split_v3

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลคำสั่ง `cat manifest.json && sha256sum …` ที่ผู้ใช้วางจาก Termux (`~/zyrquen-platform`); Claude ไม่ได้รันเอง

manifest.json (ต้นฉบับที่พิมพ์ออกมา):

```
{
  "train":  {"rows": 120, "tools": 30, "sha256": "a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7"},
  "val":    {"rows": 72,  "tools": 18, "sha256": "49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e"},
  "unseen": {"rows": 28,  "tools": 7,  "sha256": "95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba"},
  "obs_overlap": {"train_val": 1, "train_unseen": 0},
  "label": "tool-assisted, real tool outputs, group-held-out by tool"
}
```

(จัดบรรทัดใหม่ให้อ่านง่าย ค่าเหมือนต้นฉบับ)

sha256sum ของไฟล์บนดิสก์:

| ไฟล์ | sha256 |
|---|---|
| data/split_v3/train.jsonl | a13e09d068730b513114519f601bdbb78edca0cb7279aea33d3b9d825e327af7 |
| data/split_v3/val.jsonl | 49521679aed172229002c5f3b0b9ecaa70ca10fa0b61ff175b48b36a3c4ff14e |
| data/split_v3/unseen.jsonl | 95458be44bfb31258a329252e000886838402f8d976b435dd84b2620393f20ba |
| data/split_v3/train.txt | 467bbfba7d6136edd0a3e436492af98998d3a2027b9f8264d9f32b003a61491e |
| data/split_v3/val.txt | bc9994190c78acd5ebde9467d86db49dbd2617965afdea25701cc40c51a7e288 |
| data/split_v3/unseen.txt | 603c6de6885df51367530b5082a20ea33a7df7cbf727f4dc2e0f06d570aa1f1 |
| data/tool_trajectories_v2.jsonl | f9e443d2ad89eb6604e505cf4539c77006ed70150237b879174e56b9ebdc0de7 |

ผลตรวจ:
- sha256 ของ `.jsonl` ทั้ง 3 ไฟล์ตรงกับ manifest: PASS
- `tool_trajectories_v2.jsonl` ขึ้นต้น `f9e443d2ad89eb66` ตรงกับค่าที่พิมพ์ตอนสร้าง (ไฟล์ไม่เปลี่ยนตั้งแต่สร้าง): PASS (เทียบเฉพาะส่วนต้น)
- sha256 ของไฟล์ `.txt` เป็นค่าที่เพิ่งบันทึกครั้งแรก ไม่มีค่าก่อนหน้าให้เทียบ
- `git status --short` แสดงเฉพาะ `?? scripts/collect_tool_trajectories.py` ไม่แสดงไฟล์ใน `data/` (น่าจะถูก ignore แต่ยังไม่ได้ตรวจกฎ ignore: UNVERIFIED); ไม่มีไฟล์ที่ถูกแก้ (modified) ไม่มีการ commit
- smoke test: ผลที่ผู้ใช้วางซ้ำตรงกับค่าที่บันทึกไว้ (sec 417.7, final_val_loss 4.8545, test_loss 4.3723, test_accuracy 0.3069) — เป็นการวางข้อความซ้ำ ไม่ใช่การรันใหม่
- สถานะไม่เปลี่ยน: Smoke test PASS — EXECUTION ONLY; Model capability UNVERIFIED; 800M training NOT RUN; Checkpoint epoch 3 UNVERIFIED
- สถานะการสำรอง/อัปโหลดไฟล์ split_v3 ไป Drive หรือ GitHub: NOT DONE

## ภาคผนวก B (2026-12-24 19:37 ไทย) — Verified Repair ใน main, ช่องติดตั้ง dependency, การรัน test บนเครื่อง

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผล terminal ที่ผู้ใช้วางจาก `~/zyrquen-platform` (pocketlinux) และการอ่านโค้ดจากผล grep/sed; Claude ไม่ได้รันคำสั่งเอง และเข้าถึง GitHub ไม่ได้ (ผล push มาจากข้อความที่ผู้ใช้วาง)

แก้ไขข้อความก่อนหน้า (ภาคผนวกก่อนหน้า/แชท): `verified_repair.py` ใน `main` ไม่ใช่ prover "คนละแนว" แต่สืบทอดจากไฟล์ของเรา (docstring และฟังก์ชัน `_git/_blob/_resolve/_export/_run_case/_verdict/main` ตรงกับของเรา) แล้วถูกต่อยอด

ข้อเท็จจริงที่ยืนยันจากผลที่วาง:
- `main` ในเครื่องคือ `c337d31`, `origin/main` คือ `9550e50` (ตามหลัง 5 commit, เส้นตรง ยังไม่ pull); commit evidence `81b6ecf`, `9550e50` ลงชื่อบัญชีเจ้าของ repo — ไม่ทราบว่าใครสั่งทำ
- `zyrquen_autonomous_miner/verified_repair.py` ใน `main`: sha256 `99eb5ee3e29d99220511e630a062082eb74b2378ce9f659e191e7cfa32011c0c` (ไม่ตรงกับไฟล์ของเรา `5ac8aacd…`), ประวัติ commit 23 ธ.ค.: `7f98961`, `c08d98f`, `071200c`; ขนาดกว่า 840 บรรทัดหลังรวมฟังก์ชันสายขุด (`mine_repo`, `mine_many`, `benchmark_evidence`, `audit_evidence`, `call_miner_tool` ฯลฯ)
- commit `9e4fc4e` (ของเรา) ไม่มีใน clone นี้ → ถือว่าล้าสมัย ไม่ต้องแก้ push เดิม
- `.github/workflows/miner-v2-verified-repair.yml` ไม่มีใน clone นี้; ไม่พบ workflow ที่อ้างชื่อ `verified_repair` ตรง ๆ (ผลจาก grep ที่ไม่ได้พิมพ์รายการ — ตีความจากการไม่มีผลลัพธ์)

ข้อค้นพบด้านความปลอดภัย (จากการอ่านโค้ด ไม่ได้รันโจมตี):
- `ensure_repo_dependencies` เดิม: รัน `pip install` กับสเปกจาก `pyproject.toml`/`requirements.txt` ของ repo ที่ขุด บน Python ของเครื่อง ไม่มี allowlist ไม่ใช้ `--only-binary`/`--no-deps` และสเปกแบบ URL/`@` ผ่านการกรอง → สถานะ FAIL เทียบสัญญาแซนด์บ็อกซ์ network none
- patch: ทำเป็น opt-in (`ZYRQUEN_ALLOW_DEP_INSTALL=1`), ชื่อต้องอยู่ใน `ZYRQUEN_DEP_ALLOWLIST`, ปฏิเสธสเปก URL/path/extras/marker, ติดตั้งแบบ wheel เท่านั้น `--no-deps`; ฟังก์ชันเดิมเก็บไว้เป็น `_ensure_repo_dependencies_unsafe` (ไม่มีใครเรียก)
- ทดสอบ (manual เท่านั้น): ไม่ตั้ง env → ปิดการติดตั้ง คืน `[]`; ตั้ง env + allowlist `somepkg` → ปฏิเสธ `git+https://example.invalid/x.git` และ `evilpkg==1.0` ไม่ติดตั้ง คืน `[]`: PASS ทั้งสองกรณี; ไม่ได้ทดสอบเส้นทางติดตั้งจริง (UNVERIFIED); ไม่มี unit test
- ไฟล์หลัง patch: sha256 `df154dcd38ce779753a15a3b9d4d21b4e9d0de4b5e1a2b137cc87833125c032a`, เพิ่ม 53 บรรทัด ไม่ลบ
- มีจุดเรียกเดียว (`mine_repo`) และไม่ใช้ค่าที่คืน → ค่าเริ่มต้นใหม่คือข้ามการติดตั้ง; การขุด repo ที่ต้องมี dependency อาจล้มหรือได้ผล UNVERIFIED จนกว่าจะตั้ง allowlist

ช่องที่ยังเปิดอยู่ (UNVERIFIED เนื้อหา):
- `verify_candidate` รันคำสั่งทดสอบของ repo ที่ขุดผ่าน `_run` (`subprocess.run`) ใน `git worktree` บนเครื่องโดยตรง; `execute_tests` (Docker) ถูกเรียกเฉพาะเส้นทาง fail-to-pass เดิม (`_run_case`)
- ผล "verified pairs" จากสายขุด (เช่น "6 verified pairs" ของ Flask ใน commit message `7f98961`) ต้องติดป้าย host-executed, ไม่ผ่านแซนด์บ็อกซ์; ยังไม่เห็นหลักฐานการรัน (run id/artifact) ของตัวเลข 6 → UNVERIFIED
- `subprocess` ที่ยังไม่ได้ตรวจ: บรรทัด 586, 625, 637, 930, 1093 (เลขหลัง patch) และ `cmd` ที่ส่งเข้า `_run`

การนำขึ้น GitHub (ตามผล push ที่ผู้ใช้วาง):
- branch ใหม่ `fix/miner-gate-dependency-install-20261224` ขึ้นแล้ว ฐานจาก `c337d31` (ไม่ใช่ `origin/main` ล่าสุด); `main` ไม่ถูกแตะ; ยังไม่เปิด PR; ไม่ merge
- รอบแรก commit `20c18fc` ถูกสร้างด้วยตัวตนที่เป็นข้อความตัวอย่าง (ผู้ใช้ตั้ง `user.name`/`user.email` เป็นข้อความตัวอย่างจากแชท) แล้ว push
- แก้โดย `commit --amend --reset-author` เป็นตัวตนบัญชีเจ้าของ repo (noreply) และ `push --force-with-lease` เฉพาะ branch นี้ (ได้รับอนุญาตจากผู้ใช้): `20c18fc...67edd2d (forced update)` → tip ปัจจุบัน `67edd2d`
- ยังไม่ได้ตรวจผู้เขียนของ `67edd2d` จาก `git log` (ผลที่เห็นคือ amend สำเร็จ) และ `20c18fc` อาจยังเรียกด้วย sha บน GitHub ได้ชั่วคราว
- ข้อความ commit ระบุข้อจำกัดไว้ (ช่องรัน test บนเครื่อง, ทดสอบแค่ manual, ไม่มี unit test)

สถานะรวมไม่เปลี่ยน: 800M training NOT RUN; ไม่มี Tier-2 ticket; checkpoint epoch 3 UNVERIFIED; Model capability UNVERIFIED; ผลโมเดลเล็กห้ามรวมกับ native/800M
(หมายเหตุ: บรรทัดนี้ถูกแทนที่ด้วยภาคผนวก C ด้านล่าง ซึ่งพบหลักฐานว่ามีการรันฝึก epoch 3 rerun, 4 และ 5-part1 แล้ว)

## ภาคผนวก C (2026-12-25 ไทย) — พบการรันฝึก epoch 3 rerun / 4 / 5-part1 ใน Drive บัญชี Work1

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ไฟล์ log/report ขนาดเล็ก (1.6–2.7 KB, ไม่มี secret) อ่านผล Drive connector บัญชี Work1; Claude ไม่ได้รันการฝึกและไม่ได้ออก/เซ็น ticket ใด ๆ รายงานเป็นไฟล์ที่ตัวรันฝึกสร้างเอง (self-reported) ไม่ใช่หลักฐานอิสระ

ข้อค้นพบหลัก:
- ทั้ง 3 รายงานมี `authorization_mode: OWNER_AUTHORIZED_TIER2_GATE_REMOVAL` และ `tier2_gate_enforced: false` → การฝึกรันโดยไม่มี Tier-2 HMAC ticket ที่ผูก scope/SHA ขัดกับกฎโปรเจกต์ (ถ้าเจ้าของตั้งใจยกเลิกกฎ ต้องแก้คำสั่งโปรเจกต์อย่างชัดเจน ตอนนี้ยังไม่มีหลักฐานการแก้) — สถานะ: ผลชุดนี้ถือเป็นหลักฐานที่ไม่ผ่านการอนุมัติ (policy FAIL) ห้ามถือเป็นสายอนุมัติ
- ไฟล์ checkpoint (.pt) ของทั้ง 3 รัน ไม่พบใน Drive Work1 (พบเฉพาะ log) → การมีอยู่ใน Drive UNVERIFIED; hash `f918f3bd…` เคยเห็นบน mount ของ Colab ตอน 00:24 ไทย 25 ธ.ค. ก่อนที่จะหาไม่เจอในรันไทม์ถัดมา (รันไทม์ใหม่เมานต์บัญชี Work2)
- Colab แต่ละเซสชันผูกกับบัญชี Drive ต่างกัน: Work07 (23–24 ธ.ค. ช่วงเช้า), Work1 (24 ธ.ค. ช่วงรันฝึก), Work2 (25 ธ.ค.)

สายการฝึกตามรายงาน (ทั้งหมดใช้ T4, 800,401,408 params, `unseen_evaluation: NOT_RUN_NO_UNSEEN_SPLIT`):

| รัน | เวลา log (UTC) | base ckpt | train/val sha (ตามรายงาน) | ตัวอย่าง | train/val loss | ckpt ผลลัพธ์ |
|---|---|---|---|---|---|---|
| epoch 3 rerun #2 | 24 ธ.ค. 16:38 | `aed8f26c…` (epoch 2) | `9301df34…` / `a7472a79…` | 2000 | 2.8814 / 2.7314 | `0a129ff6215c5a90e01c249ea1554f5b7e0e88a03bd2748d50b8446ee45257de` |
| epoch 4 | 24 ธ.ค. 17:17 | `0a129ff6…` | `9301df34…` / `a7472a79…` | 2000 | 2.5774 / 2.5141 | `f918f3bd651368ce93cb76ef7f087accbcca604c3ec112bc1107b63df01f0979` |
| epoch 5 part1 | 24 ธ.ค. 17:45 | `f918f3bd…` | `9301df34…` / `a7472a79…` | 500 | 2.4680 / 2.4777 | `c70582343b43be39a3a303be61301e396ba1f99d1ef03600ef255286827ee9b6` |

ข้อสังเกต / ที่ยังยืนยันไม่ได้:
- มี checkpoint "epoch 3" อย่างน้อย 2 ตัวที่ต่างกัน: `e7fe319e…` (22 ธ.ค., รายงานอ้าง data `be4c34cf`/`012ab5c3`) และ `0a129ff6…` (24 ธ.ค., data `9301df34`/`a7472a79`) — เป็นการฝึกซ้ำ epoch 3 จาก base เดียวกัน (`aed8f26c`)
- loss ของ `e7fe319e` (train 2.88138, val 2.73138) ใกล้เคียงกับ rerun #2 (2.88138, 2.73139) มาก ทั้งที่รายงานอ้างชุดข้อมูลคนละชุด และค่าที่เคยวัดเองบน `a7472a79` ก็ได้ 2.731 → เป็นไปได้ว่าฟิลด์ hash ของข้อมูลในรายงาน `e7fe319e` ไม่สะท้อนข้อมูลที่ใช้จริง (UNVERIFIED) ผลการตรวจ hash ชุด `be4c34cf` จึงยืนยันแค่ตัวไฟล์ ไม่ได้ยืนยันว่ารัน epoch 3 ใช้ไฟล์นั้น
- epoch 3 rerun #2, 4, 5 ใช้ train ชุดเดียวกัน (`9301df34`, 2000 ตัวอย่าง) และ val 100 ตัวอย่างชุดเดียวกัน ไม่มี unseen → loss ที่ลดลงอาจมาจากการวนข้อมูลเดิม แยกการจำออกจากการ generalize ไม่ได้
- ตัวเลขทั้งหมดเป็น loss เท่านั้น Model capability: UNVERIFIED
- `history` ในทุกรายงานมีรายการเดียว (epoch 1 ของรันนั้น) ส่วน `completed_epoch` เป็นค่าที่รันฝึกประกาศเอง
- บัญชี Work2 ที่เมานต์ตอนนี้ไม่มีโฟลเดอร์ EPOCH4 (ผลตรวจใน Colab: ไม่พบ EPOCH4_HITS)

สถานะ (แทนที่ตารางต้นเอกสารตามหลักฐานใหม่):
- 800M training: มีการรันแล้วตามรายงาน 3 รัน (self-reported) โดยไม่มี Tier-2 ticket → ไม่ผ่านการอนุมัติ; ไม่ได้ออกโดย Claude
- Checkpoint epoch 4 / epoch 5-part1: hash ตามรายงานเท่านั้น, ไฟล์ .pt UNVERIFIED
- Model capability: UNVERIFIED

## ภาคผนวก D (2026-12-25 21:23 ไทย) — API runtime check (หยุดฝึก; เน้น Working API)

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลที่ผู้ใช้วางจาก Colab (รันไทม์ใหม่ที่ clone repo ลง `/content/zyrquen_api_check`); Claude ไม่ได้รันเอง และไม่ได้แก้โค้ดใน repo; ไม่มีการฝึก ไม่แตะ checkpoint/dataset; ไม่ push/merge/deploy

ขอบเขต: Express server + Python worker + auth + `POST /api/tool-center/execute` (native, deterministic AST; `external_models_used: false`) — ไม่ใช่ผลของโมเดล ไม่ใช่ผล tool-assisted ของโมเดลเล็ก และห้ามรวมกับ native/800M

สภาพแวดล้อมและ commit:
- repo `maewhyxng2-prog/zyrquen-platform` branch `feat/chat-first-terminal-agent-ui-20261225` HEAD `22ceb622c46de63f636b6a71b10f714cae23005c` (ตรงที่คาดไว้: PASS)
- `a0e05150…` (ที่ยืนยันก่อนหน้า) เป็น ancestor ของ `22ceb622`; diff 14 ไฟล์ (UI/CI/.nvmrc/เอกสาร/เทสต์) ไม่มี `server.ts` หรือ `python_core/` (ตรวจจากฝั่ง Claude ผ่าน fetch)
- Node: Colab เดิม v22.23.5 ไม่ตรง `engines >=24.12.0` → ติดตั้ง v24.12.0 ที่ `/content/node24` ตรวจ SHA-256 tarball ตรง SHASUMS (`bdebee27…52fd`) แล้ว `npm ci` rc 0 (มีคำเตือน EBADENGINE จากแพ็กเกจเครื่องมือเทสต์ ไม่ใช่ error; ไม่ได้รัน `npm test`)
- Python 3.13.18 (`/usr/bin/python3`)
- runtime data แยกจาก source: `ZYRQUEN_DATA_DIR=/content/zyrquen_runtime_20261225`

ผล:

| รายการ | ผล |
|---|---|
| Worker handshake (`ready: true`) + health probe, DB แยก | PASS |
| Registry: `data.calc_ast` | permission_mode `auto`, risk_tier `local_readonly`, lifecycle `READY` |
| `GET /api/health` | PASS — HTTP 200, `ok: true`, `nativeCore: ready` (counts 0 = DB ใหม่) |
| `POST /api/auth/register` | 201, ได้ token |
| `POST /api/tool-center/execute` ไม่ล็อกอิน | PASS — 401 `Authentication required` |
| `POST /api/tool-center/execute` `data.calc_ast` `2 + 3 * 4` (Bearer) | PASS — 201, `status COMPLETED`, `output.result = 14`, steps `3 Mult 4 = 12`, `2 Add 12 = 14` |
| QA ในคำตอบ | SUCCESS: native_only_policy, output_schema_contract, output_secret_hygiene ผ่านทั้งหมด (self-reported โดย server) |
| ปิด server ที่เซลล์เริ่มเอง (pid 6181) | SIGTERM (exit -15) ตามคาด |

ไฟล์หลักฐาน (Colab, ไม่ได้สำรอง): `/content/zyrquen_api_evidence_20261225.json` sha256 `5005508d7054ddfaa8aeca819a963c90bb251690db47ff48f2699adc13f77258`

sha256 ไฟล์ที่เกี่ยวข้อง (ที่ HEAD `22ceb622`):
- `server.ts` `b808eca564f0265bbd733e16262b11d546c1cd86c373df02a0d5924b8e16e4ad`
- `package.json` `9ee42b9f5625cc07a97afc585d076d545194aa7d6e9061d5932bc7dcf7dbdcf8`
- `package-lock.json` `3f0f5a53ccbc6d818890b5afc1f25136e8c9c5bbfbcaae332856258e5e4f4c26`
- `python_core/tool_center/registry.py` `24dbd3de5a1f68505253329a1e45b00cbd795f1bcbff27ff69de43d10eef183d`
- `python_core/db_bridge.py` `c7e761e7e9c1ec14ea9d520fc016fbf974f352f301209815e005cab1d842f05c`

ข้อจำกัด / ยังไม่ได้ตรวจ:
- Approval Gate และ Tier-2 gate ไม่ได้ถูกทดสอบ: `data.calc_ast` เป็น `auto`/`local_readonly` จึงไม่เข้าเส้นทางขออนุมัติ (ไม่ได้ทดสอบ capability ที่ต้องอนุมัติ เช่น เส้นทาง 202 PENDING_APPROVAL / 403 BLOCKED): NOT RUN
- Authentication ทดสอบแค่ 2 กรณี (ไม่มี token → 401; token ที่สมัครใหม่ → 201) ไม่ได้ทดสอบ token ผิด/หมดอายุ/cookie+CSRF: NOT RUN
- ทดสอบ capability เดียว นิพจน์เดียว ครั้งเดียว; ไม่ได้ทดสอบนิพจน์อันตราย/ผิดรูป (ความปลอดภัยของ AST evaluator UNVERIFIED)
- ไม่ได้รันชุดเทสต์ของโปรเจกต์ (`npm test`): NOT RUN
- ผู้ใช้ทดสอบสมัครชั่วคราวใน DB runtime ที่ `/content` เท่านั้น (รหัสผ่านและ token ไม่ถูกพิมพ์)
- การสำรองไฟล์หลักฐานนี้ไป Drive/GitHub: NOT DONE (Colab รีเซ็ตรันไทม์ได้ ไฟล์ใน `/content` อาจหาย)
- สถานะอื่นไม่เปลี่ยน: 800M training หยุด (ไม่มี ticket Tier-2 ที่ใช้ได้), Model capability UNVERIFIED

## ภาคผนวก E (2026-12-26 05:55 ไทย) — ตรวจ dataset tasks_v4 (507 แถว) และชุด tasks_v4_clean

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: (1) การอ่านไฟล์จาก branch `origin/data/repo-tasks-v3` commit `6f5653c3fbbfc90622a4617b9f43770b4727af77` ฝั่ง Claude (อ่านอย่างเดียว) (2) ล็อก terminal และผลสคริปต์ที่ผู้ใช้รันเองบน Termux/pocketlinux; Claude ไม่ได้รันการขุดหรือเทสต์ ไม่ได้แตะ repo; ไม่มีการฝึก ไม่มี push โดย Claude (push ของ `data/repo-tasks-v3` ทำโดยผู้ใช้)

ป้ายข้อมูล (ต้องติดทุกครั้ง): **mutation-based** = โค้ดจริงที่ commit เดียวต่อ repo (flask `49943b5a`, click `600d7720`, requests `76dfda3d`) + บั๊กบรรทัดเดียวที่ฉีดเอง + ผลล้มของเทสต์จริง; ไม่ใช่การซ่อมบั๊กจากประวัติ commit จริง; รัน `pytest` บนเครื่องผู้ใช้ตรง ๆ (host-executed, ไม่ผ่านแซนด์บ็อกซ์); หลักฐานเป็นไฟล์ที่ miner สร้างเอง (self-reported); ห้ามรวมกับคู่จาก Miner V2 (fix commit จริง) หรือผล native/800M

ผลตรวจ tasks_v4 (507 แถว = v3 144 + ใหม่ 364 − ซ้ำ 1):
- sha256 ของ `tasks_v4.jsonl` และไฟล์ split ตรง manifest: PASS (`09bcab20…`, train `a6f0afc1…`, val `4851c61c…`, unseen `bd2f3bf2…`)
- ทุกแถวต่างจากโค้ดที่ถูกต้อง 1 บรรทัด (diff 2 บรรทัด = หนึ่งลบหนึ่งเพิ่ม) เป็นผลจากวิธีสร้าง ไม่ใช่ธรรมชาติของบั๊ก
- 228 function, 3 commit; split แบ่งตาม function ไม่ใช่ repo: ทั้ง 3 repo อยู่ในทุก split, ไฟล์เดียวกันข้าม split 8–18 ไฟล์ → "unseen" = function ที่ไม่เคยเห็น ไม่ใช่ repo ที่ไม่เคยเห็น
- คู่ diff ซ้ำข้าม split: train–val 7, train–unseen 2
- failure_message: 504/507 มีข้อความ error จริงจากเทสต์ (ตรวจด้วย regex), ไม่พบ `ModuleNotFoundError`; 1 แถวเป็น `TIMEOUT` (miner นับ returncode ≠ 0 เป็นล้ม); ข้อความถูกตัดท้ายในหลายแถว
- ความยาว (byte, ผู้ใช้รัน): โจทย์+โค้ดเต็มฟังก์ชัน median 1498, ≤2048 ได้ 363/507; โจทย์+patch median 972, p90 1622, max 1841, ≤2048 ได้ 507/507
- การเทียบกับหลักฐาน (`evidence_termux_*.jsonl` 1,465 บันทึก, `verified_pair=True` 389, ธง original_test_pass/mutated_test_fail สอดคล้อง): 388 แถวของ v4 ตรงกับบันทึกที่ยืนยัน (โค้ดตรงทุกแถว); 119 แถวไม่มี (มาจาก v3, ไม่พบไฟล์หลักฐานเดิม `evidence_termux.jsonl` — ถูกเปลี่ยนชื่อโดย sed ก่อนหน้า/ไม่อยู่ในโฟลเดอร์); 14 ใน 119 ขัดกับหลักฐาน (ปรากฏเป็น `verified_pair=False`)
- ความพยายามรันซ้ำคู่ที่ยืนยันแล้ว 1 คู่ (`repos_par/flask_w0`) ล้มเพราะ `PYTHONPATH` ของสคริปต์รันซ้ำไม่มี click (ปัญหาของสคริปต์ ไม่ใช่ข้อมูล) → การรันซ้ำอิสระ: NOT RUN

ผล `tasks_v4_clean` (ผู้ใช้รันสคริปต์ที่ Claude เขียน; อ่านจาก git ไม่แก้ repo; เขียนลง `~/zyrquen_data_clean_20261226` นอก repo; ตรวจ assert ไม่มีกลุ่ม (repo,file,function) ซ้ำข้าม split: ผ่าน):

| ไฟล์ | แถว | sha256 |
|---|---|---|
| tasks_v4_clean_train.jsonl | 314 | `d8f6439acd2657144492e5b88efdee785a2c60a375f2f791eff75c4e6661ca6d` |
| tasks_v4_clean_val.jsonl | 26 | `931a545ba6fbea71591d8af159b161b9f32f2fe9bba9199c171cb98a5a034781` |
| tasks_v4_clean_unseen.jsonl | 36 | `c65aa4ecae46ecf714c2a2011a54511a9830633e33138892511beffa77989026` |
| excluded_unverified.jsonl (v3 ไม่มีหลักฐาน) | 105 | `2e2abffffc84cfd9136754bae879ec2f9e271939b2a57479acacece6d64ca3d8` |
| excluded_conflict.jsonl | 14 | `16e26db2612de3004954174316f493e426787a6f137b4b5750474988b1fd669c` |
| excluded_timeout.jsonl | 1 | `4d5f9d806519180049c96488ec56167e4252e717d9479027959de9184c03c8ac` |
| excluded_near_duplicate.jsonl | 11 | `0d11ba9562b8ee44e433c718a5e4c38c9f38cc68dc73439f31812defbd1766c` |

`manifest_clean.json` sha256 `a0d0b7413f55f8fc7b52b76988517549bcc7139197ff03ab28724fcc4fb6a509`; ผลรวม 314+26+36+105+14+1+11 = 507 (ตรวจเลขแล้ว)

ข้อจำกัด:
- clean = 376 แถว; val 26 และ unseen 36 เล็กมาก ผลวัดแกว่ง
- การยืนยันเป็น host-executed + self-reported; ยังไม่มีการรันซ้ำอิสระหรือในแซนด์บ็อกซ์
- ผลจากชุดนี้บอกได้แค่ความสามารถซ่อมบั๊กที่ฉีดในโค้ด 3 repo ที่เห็น function มาแล้วบางส่วน ไม่ใช่ความสามารถซ่อมบั๊กจริงหรือข้าม repo
- ไฟล์ clean อยู่บนเครื่องผู้ใช้เท่านั้น: ยังไม่ได้ commit/push/สำรอง (NOT DONE)

ข้อเสนอที่ยังไม่ได้ตัดสิน: ใช้ patch เป็นคำตอบ (ฉันแนะนำรูปแบบ SEARCH/REPLACE แทน unified diff เพราะโมเดล byte-level ไม่ต้องคำนวณเลขบรรทัด); ผู้ใช้เอนไปทาง patch — การตัดสินใจรูปแบบสุดท้าย: PENDING

สถานะการฝึก: NOT RUN ยังไม่เริ่ม; ต้องมี Tier-2 HMAC ticket ที่ผูกกับ SHA ของ dataset ชุดนี้และ checkpoint ฐาน (ฐานที่ตรวจ hash แล้ว: epoch 2 `aed8f26c…`); Claude ไม่ออกและไม่เซ็น ticket; Model capability UNVERIFIED

## ภาคผนวก F (2026-12-26 05:57 ไทย) — ค้นหลักฐานของ 119 แถว v3 ที่ถูกตัดออก

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผล `find`, `sha256sum`, `ls` และสคริปต์เทียบที่ผู้ใช้รันบน Termux (อ่านอย่างเดียว); Claude ไม่ได้รันเอง

- ไม่พบไฟล์หลักฐานเก่า `evidence_termux.jsonl` ในรัศมีค้นหา (`find ~ -maxdepth 4`); พบเฉพาะไฟล์แยกตาม repo 3 ไฟล์ใน `data/repo_tasks/` และสำเนา 3 ไฟล์ใน `~/zyrquen_backup/` (แก้ไขเมื่อ 26 ธ.ค. 03:46)
- สำเนา backup ไม่ใช่ไฟล์เดียวกับใน repo (sha256 ต่างทุกไฟล์): backup มี 239 คีย์ (ยืนยันแล้ว 59) และทั้ง 239 คีย์อยู่ในไฟล์ปัจจุบัน (ไม่มีคีย์ที่มีเฉพาะใน backup) → backup ไม่เพิ่มหลักฐานใหม่
- ผลเทียบกับแถวที่ตัดออก: `excluded_unverified` 105 แถว → absent ใน backup ทั้งหมด (105/105); `excluded_conflict` 14 แถว → backup ระบุ `verified_pair=False` เช่นเดียวกับไฟล์ปัจจุบัน (14/14)
- ข้อสรุป: 119 แถวนี้ไม่มีหลักฐานการยืนยันที่ค้นพบบนเครื่อง และ 14 แถวมีหลักฐานสองชุดที่ตรงกันว่า mutation ไม่ทำให้เทสต์ล้ม → ไม่เข้าชุดฝึก; ที่มาของการยืนยัน v3 ไม่ชัด (UNVERIFIED) จึงไม่ควรเชื่อป้าย "verified" ของ `tasks_v3` ส่วนที่ไม่มีหลักฐานรองรับ
- ชุด `tasks_v4_clean` (376 แถว) คงเดิม ไม่มีการเปลี่ยนแปลง
- พบไฟล์อื่นที่ยังไม่ได้ตรวจ (ยังไม่เปิดดู จึงไม่ทราบจำนวนแถว ที่มา หรือผลยืนยัน): `evidence/miner-{click,httpx,live}-*/repair_pairs.jsonl`, `reports/httpx_real_repair_mining_20261219/v6_real_repair_*.jsonl` (ชื่อบ่งชี้ว่าเป็นคู่ซ่อมจากการขุดจริง) และ `resume_10056/CANDIDATE_DATASETS/*.jsonl` (ที่มา/การตรวจ leakage ไม่ทราบ) — UNVERIFIED; ถ้านำมาใช้ ต้องติดป้ายแยกจากชุด mutation เสมอ

## ภาคผนวก G (2026-12-26 06:02 ไทย) — ตรวจไฟล์ "ซ่อมจริง" และชุดใน resume_10056 (อ่านอย่างเดียว)

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลสคริปต์อ่านอย่างเดียวที่ผู้ใช้รันบน Termux (นับแถว/sha256/ชื่อฟิลด์/ค่าสถานะ); Claude ไม่ได้เปิดเนื้อไฟล์เอง ไม่ได้แก้ไฟล์ใด; ผลทั้งหมดเป็นรายงานของ miner เอง (self-reported)

ไฟล์คู่ซ่อมจากการขุด fix commit จริง (มี commit/parent/patch จริง ต่างจากชุด mutation) — ผลยืนยัน:

| ไฟล์ | แถว | สถานะ | sha256 |
|---|---|---|---|
| evidence/miner-click-20261223_141242/repair_pairs.jsonl | 453 | UNVERIFIED 453 | `4332a9189d56ae1fcaeb97c6a40ad7cd520be3ac69e8dc8bbdb91e043426154b` |
| evidence/miner-httpx-20261223_140430/repair_pairs.jsonl | 591 | UNVERIFIED 591 | `c81b82584a4a7b83a7b9ed7292375177f631a7939b38ced55ccd6019611083d2` |
| evidence/miner-live-20261223_134552/repair_pairs.jsonl | 418 | UNVERIFIED 418 | `c4a9a57475dcb2179b5f04a07e448039db7b9b2c53c2a5c0389c00a25c6f19fb` |
| reports/httpx_real_repair_mining_20261219/v6_real_repair_all_candidates.jsonl | 49 | VERIFIED 9, UNVERIFIED 38, FAILED 2 | `cbb849f073968e1f1b4c4cafa6fbb55e7ce363e3b8100f5dba35eee063aed471` |
| reports/httpx_real_repair_mining_20261219/v6_real_repair_dataset.jsonl | 9 | VERIFIED 9 | `e1d18f729af8b40f9ba4960b4a6995f87d932819f6a907c841e0513a90dff256` |

ข้อสังเกต:
- `miner-*/repair_pairs.jsonl` (รวม 1,462 คู่): ทุกแถว `UNVERIFIED` และ `verification.patch_applied: False` ในแถวตัวอย่าง → ยังไม่มีคู่ใดผ่านการยืนยัน; ไม่ใช่ข้อมูลฝึกที่ใช้ได้ในสภาพนี้; ไม่ผ่านตัวกรอง "bug fix" (ตัวอย่างมี `Release 0.29`, `Remove more deprecated functionality`, `Expand sidebar by default`); ไฟล์เก็บไฟล์เต็มก่อน/หลัง (20–45 MB) ไม่พอดี 2048 byte; `miner-live` ดูเป็นการขุด repo ของโปรเจกต์เอง (เช่น `python_core/zyrquen_800m/train.py`)
- v6 httpx: 9 แถว `VERIFIED` ด้วยเหตุผล `fail_before_pass_after_linked_to_diff` (มี commit/parent จริง) = คู่ซ่อมจริงที่ยืนยันโดย miner เพียงชุดเดียวที่พบ; n=9 เล็กเกินกว่าจะใช้ฝึก; ไม่มีการรันซ้ำอิสระ; ไม่ทราบว่ามีงานแก้ typo อยู่ในกลุ่ม 9 หรือไม่ (ใน 49 แถวมีหัวข้อ "Fix typos")
- ขอบเขตการยืนยัน Miner V2 (357 คู่) ยังเป็น SHA_EQUAL เท่านั้น (`repair_correctness UNVERIFIED`)

ชุดใน `resume_10056/` (ที่มา/ความสังเคราะห์ UNVERIFIED — ห้ามนับเป็นข้อมูลจริงจนกว่าจะตรวจ):
- ชุดข้อความขนาดใหญ่ `train_zyrquen_*` (ฟิลด์ id/category/difficulty/text/source[/verification_criteria]) 3,000–25,000 แถวต่อไฟล์ ไม่ใช่คู่ซ่อมบั๊ก
- ชุดเกี่ยวกับซ่อมมีขนาดเล็กมาก: train_clean_coding_repair 34, train_multifile_repo_repair 15, train_repo_repair_v2_expanded 205, train_scaled_coding_repair 53; val 4/4/16/4; `dataset_eq_v1.jsonl` 121 (ฟิลด์ file/class/code)
- ไฟล์ซ้ำ (sha เดียวกัน): `train_zyrquen_25000_v4` = `train_zyrquen_100k_v5_shard0` (`19122f230bd9…`); `val_clean_coding_repair` = `val_scaled_coding_repair` (`04914437e905…`) → ระวังการรั่วหากใช้ฝึกและวัดคู่กัน
- ไม่พบแถวซ้ำภายในไฟล์ (dup 0) ในทุกไฟล์ที่ตรวจ

ข้อสรุป:
- ข้อมูลซ่อมจริงที่ยืนยันแล้วมี 9 คู่ (httpx) → ใช้เป็นชุดวัดแยก (real-fix probe) ได้อย่างมาก ไม่ใช่ชุดฝึก
- ชุดที่ใหญ่ที่สุดที่มีหลักฐานรองรับยังเป็น `tasks_v4_clean` 376 แถว (mutation-based, host-executed)
- ทางที่ทำให้ได้คู่ซ่อมจริงเพิ่ม: รัน verified-repair harness (ในแซนด์บ็อกซ์) กับคู่ใน `miner-click`/`miner-httpx` — ยัง NOT RUN; branch `fix/miner-gate-dependency-install-20261224` ยังไม่ merge
- การฝึก: NOT RUN; Model capability: UNVERIFIED

## ภาคผนวก H (2026-12-26 06:05 ไทย) — นำชุด tasks_v4_clean ขึ้น GitHub (branch ใหม่)

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน คำสั่ง push ทำโดยผู้ใช้ตามคำสั่งชัดเจน ("อย่าลืมอัปเดทไปกิตฮับด้วย") Claude ไม่ได้ push (บัญชี GitHub ไม่ได้เชื่อมกับเซสชันนี้) แต่ตรวจผลจากฝั่ง remote ด้วยการ fetch (อ่านอย่างเดียว)

- branch ใหม่: `data/tasks-v4-clean-20261226` commit `eff7a14` ฐานจาก `6f5653c` (`origin/data/repo-tasks-v3`); `main` และ branch `data/repo-tasks-v3` ไม่ถูกแตะ; ยังไม่เปิด PR ไม่ merge
- เพิ่ม 4 ไฟล์ (412 บรรทัด) ใน `data/repo_tasks/clean_20261226/`: manifest + train/val/unseen
- ตรวจ sha256 บนเครื่องผู้ใช้ก่อน commit ตรงกับภาคผนวก E ทุกไฟล์: PASS (manifest `a0d0b741…`, train `d8f6439a…`, val `931a545b…`, unseen `c65aa4ec…`)
- ตรวจจาก remote (Claude): ต้นของ sha256 ของไฟล์บน GitHub ตรงกับที่บันทึกไว้ และจำนวนแถว 314/26/36: PASS
- ไม่ได้ push ไฟล์ `excluded_*` (อยู่ในเครื่องผู้ใช้ `~/zyrquen_data_clean_20261226`); เอกสารหลักฐานฉบับนี้ยังไม่อยู่ใน git (อยู่ในโปรเจกต์ Claude เท่านั้น)
- ป้ายข้อมูลคงเดิม: mutation-based, host-executed, self-reported; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก I (2026-12-26 06:10 ไทย) — แปลงเป็น SEARCH/REPLACE และพบ "เฉลยอยู่ในคอมเมนต์"

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลสคริปต์ที่ผู้ใช้รันบน Termux (Claude เขียนสคริปต์) และการนับจากไฟล์บน branch GitHub `data/tasks-v4-clean-20261226` ฝั่ง Claude (อ่านอย่างเดียว)

การแปลง (ผู้ใช้รัน): จาก `tasks_v4_clean` → `~/zyrquen_sr_20261226/` (เครื่องผู้ใช้ ยังไม่ push); สคริปต์ตรวจ sha256 ของข้อมูลต้นทางก่อน และ apply บล็อก SEARCH/REPLACE กลับที่โค้ดที่ฉีดบั๊กต้องได้โค้ดที่ถูกต้องตรงทุกไบต์ — ผล roundtrip: 314/314, 26/26, 36/36: PASS

| ไฟล์ | แถว | sha256 |
|---|---|---|
| sr_train.jsonl | 314 | `8efa870c0f0a0bb2da5bf3c7d7253d934bc1beb4745df198bf4cb296a5574f73` |
| sr_val.jsonl | 26 | `2deebdba0d2184c3d30f4efcbe8b40838cc8bd6f5940c5dc60472198be9219dd` |
| sr_unseen.jsonl | 36 | `39fabab26bcaef3a6af37331319687ad7707bdc0df130489ddd4317fb34da59b` |
| manifest_sr.json | — | `d4fe6015499c40e4647d3bc98d52a2dc78ca6e51f92c3ebe5510f82ace2ec8c7` |

ขนาดคำตอบ (byte): train median 123, p90 178, max 246; val median 126, max 215; unseen median 118, max 221. โจทย์+คำตอบ ≤2048 ครบทุกแถว (max 1744). ต้องเพิ่มบรรทัดบริบทสูงสุด 1 บรรทัดเพื่อให้บล็อก SEARCH ไม่ซ้ำ

ข้อค้นพบสำคัญ (ฝั่ง Claude นับจากไฟล์ใน branch; ใช้การจับคู่ข้อความ ไม่ใช่การรันเทสต์): บั๊กตระกูล `return` จำนวนมากถูกสร้างโดยแทนบรรทัดเดิมด้วย `return None # <โค้ดเดิม>` → **เฉลยอยู่ในคอมเมนต์บนบรรทัดที่พัง** เช่น `return None # quote(uri, safe=safe_without_percent)`
- พบ 110 จาก 376 แถว (train 88, val 9, unseen 13) ที่คอมเมนต์ในบรรทัดที่พังเป็นส่วนหนึ่งของบรรทัดที่แก้แล้ว; ตระกูล return 106 จาก 145; ตระกูลอื่นรวม 4 แถว
- ผลกระทบ: โมเดลเรียนทางลัด "คัดลอกจากคอมเมนต์" ได้โดยไม่ซ่อมจริง ผล loss/exact-match บนแถวเหล่านี้จึงวัดความสามารถซ่อมไม่ได้ (ทั้งฝึกและวัด)
- ข้อเสนอ (ยังไม่ได้ทำ): เพิ่มฟิลด์ธง `fix_in_comment` โดยไม่แก้โค้ด/ผลยืนยันเดิม; ฝึกและวัดเฉพาะแถวที่ไม่ติดธง (train 226, val 17, unseen 23) หรือรายงานแยก; ชุดเล็กลงอีก → ต้องการข้อมูลที่ยืนยันแล้วเพิ่ม
- ข้อจำกัดของการนับ: รูปแบบการจับคู่อย่างง่าย อาจนับขาด/เกินเล็กน้อย (UNVERIFIED ระดับแถว)

สถานะ: ผล SR ยังไม่ push; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก J (2026-12-26 06:12 ไทย) — เพิ่มธง fix_in_comment และชุด noleak

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลสคริปต์ที่ผู้ใช้รันบน Termux (Claude เขียนสคริปต์); อ่านชุด SR ต้นทางหลังตรวจ sha256 ตรงภาคผนวก I; ไม่แก้โค้ด/คำตอบ/ผลยืนยันเดิม เพิ่มฟิลด์ `fix_in_comment` เท่านั้น; เขียนลง `~/zyrquen_sr_flagged_20261226/` (เครื่องผู้ใช้ ยังไม่ push)

กติกาของธง: คอมเมนต์ (ยาว ≥8 ตัวอักษร) บนบรรทัดที่พัง ซึ่งเป็นส่วนหนึ่งของบรรทัดที่แก้แล้ว (จับคู่ข้อความอย่างง่าย; ไม่ได้ยืนยันระดับแถวด้วยตา)

| split | แถว | ติดธง | noleak | sha256 (full) | sha256 (noleak) |
|---|---|---|---|---|---|
| train | 314 | 88 | 226 | `581438887d68064f82c99a953c1fb4a5f7e640dfaa549ffb675f4207746937d0` | `07c2b182978d97bff30a7f0ed942da7cce2d195262c16343b192efd73b167297` |
| val | 26 | 9 | 17 | `8e203a25251e89266cb9a3171a198e946584e3438cfda2248b62d55e108bbf91` | `7a7df95fcf8e7e41bccae1cc69d8303a39300be229dff0f74654ef5b66d4d67d` |
| unseen | 36 | 13 | 23 | `91669065c56bf00c21a1f67f56bb4700022be2a0f78fa2e57c344b879dca266a` | `7ebed30db103615dc339e1214182cad62b42b10822ee12ce8889201510d7c9d5` |

`manifest_flagged.json` sha256 `4ff7f251ddc170178a57b0b53b17c04dbb45ce077a56a5481acc9fe13ab0d9ed`

- ตัวเลขตรงกับที่ Claude นับจากไฟล์ใน GitHub ล่วงหน้า (88/9/13 ติดธง; 226/17/23 noleak): PASS (สอดคล้องกันสองทาง)
- ชุด noleak รวม 266 แถว เล็กมาก (val 17, unseen 23): ผลวัดแกว่งแรง ใช้ยืนยันความสามารถไม่ได้
- ยังไม่ได้ตรวจการรั่วรูปแบบอื่น (เช่น เฉลยอยู่ใน docstring/ข้อความ/ชื่อในบริบท) และบั๊กยังเป็นแบบฉีดเอง host-executed self-reported
- ข้อเสนอ: ฝึก/วัดเฉพาะ noleak; รายงานแถวติดธงแยก หรือไม่ใช้
- การฝึก: NOT RUN (ต้อง Tier-2 HMAC ticket ที่ผูก SHA ของชุดที่ใช้จริง + checkpoint ฐาน; Claude ไม่ออก/ไม่เซ็น); Model capability: UNVERIFIED

## ภาคผนวก K (2026-12-26 11:50 ไทย) — ผู้สมัครคู่ซ่อมจริง (click/httpx) และข้อจำกัดของตัวยืนยันในแซนด์บ็อกซ์

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: การอ่านโค้ดจาก `origin/main` ฝั่ง Claude (อ่านอย่างเดียว) และผลสคริปต์นับ/รายการที่ผู้ใช้รันบน Termux; ยังไม่มีการรันตัวยืนยัน ไม่มีการแก้ repo ไม่มี push

สถานะของ `evidence/miner-*/repair_pairs.jsonl` (1,462 แถว): `UNVERIFIED` คือป้ายเริ่มต้นของการสกัด (โค้ด: "Extraction only; no repair or test execution performed") ไม่ใช่ผลล้มเหลว

ผลนับ (ผู้ใช้รัน; เกณฑ์จากหัวข้อ commit เป็นการเดา ไม่ใช่การยืนยันว่าเป็นบั๊ก):

| repo | commit ไม่ซ้ำ | หัวข้อคล้ายแก้บั๊ก | แก้ทั้งซอร์สและเทสต์ |
|---|---|---|---|
| click | 176 | 35 | 24 |
| httpx | 217 | 27 | 15 |

- ไฟล์รายการผู้สมัคร `~/real_fix_candidates_20261226.jsonl` (เครื่องผู้ใช้; ไม่มีเนื้อโค้ด): 39 แถว (click 24, httpx 15) sha256 `95f90a05ebfa2a609c895f5fb4d151178134e79504839289c672266cdb983783`
- httpx ≥2 รายการซ้ำกับชุด v6 ที่ miner ยืนยันแล้ว 9 คู่ (`Fix encode host`, `Clarified error when header value is None`)
- คาดว่าหลังยืนยันจริงเหลือราว 20–30 คู่ (ประมาณการ ไม่ใช่ผลรัน)

ข้อจำกัดของตัวยืนยันในแซนด์บ็อกซ์ (จากโค้ด `origin/main`):
- ฮาร์ดโค้ดคำสั่ง `python <test_file> -v` (verified_repair.main / repair_mining) และ image ต้อง pin ด้วย digest; `python:3.12-slim` ไม่มี pytest/dependency ของ click/httpx และเครือข่ายปิด → เทสต์ของ click/httpx รันไม่ได้ใน image นี้ ทำให้ผลก่อนหน้าได้แค่ smoke (CONTROLLED_PRINT_SMOKE_ONLY)
- ทาง A (แซนด์บ็อกซ์เข้ม) ต้องแก้โค้ดหลายจุด: ตัวเลือกคำสั่ง pytest, ส่งออกทั้งต้นไม้ซอร์สแทนเฉพาะไฟล์ที่แก้, image ที่ติดตั้ง dependency พร้อม digest (ต้อง push registry) + workflow ใหม่ → ต้องได้รับอนุมัติ; ยังไม่ได้ทำ
- ทาง C (host): `cli verify-repairs` มีอยู่แล้ว; รัน pytest ใน git worktree บนเครื่อง; ถือ returncode 2–5 เป็น `ENVIRONMENT_BLOCKED` ไม่นับเป็น VERIFIED (เข้มกว่า miner Termux ที่ถือ returncode ≠ 0 เป็นล้ม) → ผลต้องติดป้าย host-executed
- sandbox ของ Claude มีคำสั่ง `docker` แต่ daemon ไม่ทำงาน: รันที่นี่ไม่ได้ (NOT RUN)
- `main` ปัจจุบันมี gate ของการติดตั้ง dependency แล้ว (ตรวจจากไฟล์: `ZYRQUEN_ALLOW_DEP_INSTALL=1` opt-in); branch แก้เดิมไม่อยู่บน remote แล้ว (ไม่ได้ตรวจเส้นทาง merge)

ข้อสรุป: ข้อมูลซ่อมจริงมีน้อยเกินกว่าจะฝึก ใช้เป็นชุดวัดแยก (real-fix probe) เท่านั้น; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก L (2026-12-26 12:00 ไทย) — รัน `verify-repairs` กับ pallets/click (host-executed)

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผล terminal ที่ผู้ใช้วางจากเทอร์มินัล pocketlinux (Claude ไม่ได้รันเอง); ไม่แก้ repo/โค้ด; ไม่มี push; ผู้ใช้เป็นผู้เตรียมเครื่องมือเอง (python3 3.13.5, pytest 8.3.5 มีอยู่แล้ว; สร้างลิงก์ `~/bin/python` → python3 เฉพาะ PATH ของคำสั่ง)

เงื่อนไขการรัน: `python3 -m zyrquen_autonomous_miner.cli verify-repairs --repo ~/repos/click --max-commits 500 --limit 40 --timeout-seconds 180`; โค้ดของโปรเจกต์ commit `4d164a7` (pocketlinux, มี `verify-repairs` และ gate ติดตั้ง dependency); clone ใหม่ของ `pallets/click` (3,450 commit; ประวัติปัจจุบันของ upstream อาจต่างจากชุดที่ขุดเมื่อ 23 ธ.ค.)

ผล (JSON สรุปท้ายสคริปต์): `status REPAIR_VERIFICATION_COMPLETE`, `verification_level FAIL_BEFORE_TO_PASS_AFTER`

| สถานะ | จำนวน |
|---|---|
| VERIFIED_REPAIR | 28 |
| FLAKY_TIMEOUT | 1 |
| UNVERIFIED | 11 (10 = ไม่มีไฟล์เทสต์ใน commit; 1 = เทสต์ผ่านก่อนแก้) |

รวม 40 (ชนเพดาน `--limit 40`; อาจมีผู้สมัครเพิ่มที่ยังไม่ได้ตรวจ — UNVERIFIED)

- ผลละเอียดอยู่ใน `/home/pocketlinux/real_fix_verify_click_20261226.json` (เครื่องผู้ใช้); sha256 ของไฟล์: ยังไม่ได้ตรวจ (NOT DONE); ข้อความที่วางเห็นเฉพาะหาง 60 บรรทัด (ประมาณ 16 รายการ VERIFIED + UNVERIFIED) ส่วนที่เหลือเห็นจากตัวเลขสรุปเท่านั้น
- เสริมความเชื่อถือ: รอบนี้ใช้ตัวตรวจที่ถือ returncode 2–5 เป็น `ENVIRONMENT_BLOCKED` (ไม่นับเป็นยืนยัน) ต่างจาก miner Termux ที่ถือ returncode ≠ 0 เป็นล้ม
- ข้อจำกัด: (1) host-executed ไม่ผ่านแซนด์บ็อกซ์ (2) `VERIFIED_REPAIR` พิสูจน์แค่ว่าเทสต์ของ commit ล้มก่อนแก้และผ่านหลังแก้ ไม่ได้พิสูจน์ว่าเป็นการแก้บั๊ก — มีหัวข้อที่เป็นฟีเจอร์ เช่น "Add NoSuchCommand exception with suggestions…" และโค้ดนับ `cannot import name` ก่อนแก้เป็น fail-before (เทสต์ที่อ้างสัญลักษณ์ใหม่) จึงต้องจัดประเภทก่อนใช้ (`change_kind NOT_CLASSIFIED`) (3) patch ของ commit จริงอาจแก้หลายบรรทัด/หลายไฟล์ ต่างจากชุด mutation ที่แก้บรรทัดเดียว (4) เป็น repo เดียว (click)
- สถานะ: คู่ซ่อมจริงจาก click ที่ผ่าน FAIL→PASS บน host = 28 (ก่อนจัดประเภท); ใช้เป็นชุดวัดแยก (real-fix probe) ไม่ใช่ชุดฝึก; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก M (2026-12-26 12:06 ไทย) — สรุปไฟล์ผล verify-repairs ของ click

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผลสคริปต์อ่านอย่างเดียวที่ผู้ใช้รันบน pocketlinux (Claude เขียนสคริปต์ `~/summ.py`); ไม่แก้ repo; ไม่มี push

- ไฟล์ผล `/home/pocketlinux/real_fix_verify_click_20261226.json` (รูปแบบ JSONL หนึ่งออบเจ็กต์ต่อบรรทัด) ขนาด 73,081 byte sha256 `f6c0f3ad969f85d849ca313fa4006897211493b00812a19773d792b402014535`
- ผลรวมตรงกับสรุปของตัวยืนยัน: 40 แถว = VERIFIED_REPAIR 28, FLAKY_TIMEOUT 1, UNVERIFIED 11
- ใน 28 คู่ที่ผ่าน: ล้มก่อนแก้ด้วย assertion ทั้งหมด (NEWSYM = `cannot import name` 0 คู่) — เกณฑ์นี้ตรวจแค่ข้อความ `cannot import name` จึงยังไม่พิสูจน์ว่าไม่ใช่ฟีเจอร์ (เทสต์ที่อ้างสัญลักษณ์ใหม่แล้วล้มด้วย AttributeError/NameError จะไม่ถูกจับ); มีหัวข้อที่เป็นฟีเจอร์ในรายการ เช่น "Add NoSuchCommand exception with suggestions…" → การจัดประเภทบั๊ก/ฟีเจอร์: UNVERIFIED
- จำนวนไฟล์ซอร์สที่แก้ต่อ commit: 1 ไฟล์ 26 คู่, 3 ไฟล์ 1 คู่, 4 ไฟล์ 1 คู่; ไฟล์เทสต์ต่อ commit: 1 ไฟล์ 21 คู่, 2 ไฟล์ 7 คู่
- FLAKY_TIMEOUT 1 รายการ: `7eb57cff` "Fix pager test race by raising before yield" (ไม่นับเป็นผ่าน)
- UNVERIFIED ที่เห็นในหางผล 8 รายการเป็น "ไม่มีไฟล์เทสต์ใน commit" (สอดคล้องกับตัวเลข 10 รายการรวม)
- ยังไม่ได้ทำ: ตรวจรายการ 28 หัวข้อแบบเต็ม, แยกบั๊ก/ฟีเจอร์, จำนวนบรรทัดที่แก้ต่อคู่, รันกับ httpx, แปลงเป็นรูปแบบคำตอบ, รันซ้ำอิสระ/ในแซนด์บ็อกซ์
- แก้ไขความผิดพลาดในการทำงานของ Claude: เคยเขียนไฟล์ไปยัง path ที่พิมพ์ผิด (`claude/evidence_update_20261226.md`) เป็นเอกสารเปล่าชั่วคราว แล้วลบทิ้งทันที เอกสารหลักฐานฉบับจริงไม่ได้รับผลกระทบ
- สถานะ: ชุดวัดซ่อมจริง click ที่ผ่าน FAIL→PASS บน host = 28 (ก่อนจัดประเภท) ; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก N (2026-12-26 12:10 ไทย) — จัดกลุ่ม 28 คู่ click ตามหัวข้อ commit (การเดา ไม่ใช่การพิสูจน์)

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: รายการ hash/จำนวนไฟล์ซอร์ส/หัวข้อ 28 รายการที่ผู้ใช้วางจากสคริปต์ `~/subj.py` (อ่านอย่างเดียว) การจัดกลุ่มทำโดย Claude จากข้อความหัวข้ออย่างเดียว ไม่ได้อ่านโค้ดหรือ diff จึงเป็น UNVERIFIED ระดับแถว

| กลุ่ม | จำนวน | รายการ (hash 8 ตัว) |
|---|---|---|
| น่าจะเป็นบั๊ก (หัวข้อเป็น Fix/พฤติกรรมผิด) | 23 | 7e2545f4, c53d3732, f67c2bb6, f58ca3e8, bec59289, 762c97ee, 82f377c5, b7e5fd4c, 7d05a59b, 0551bf53, a09c1c65, fc6c7c47, 19fd4d6e, 2468b709, 1241abae, d340b0c1, 546f2851, 91de59c6, ecb99836, e002dbc4, e0033315, 05b795c9, ee56925b |
| กำกวม/ผสม | 4 | 07c909f2 (Validate… + fix), c8ca29bd (use pathlib to resolve symlinks), 986f322e (resolve relative symlinks), 985ca165 (show help text with invalid default) |
| น่าจะเป็นฟีเจอร์ | 1 | 831c8f09 (Add NoSuchCommand exception with suggestions…; แก้ซอร์ส 4 ไฟล์) |

ข้อสังเกต:
- `b7e5fd4c` และ `19fd4d6e` เป็นหัวข้อเรื่อง fish completion/multiline help เหมือนกัน (คนละ commit; อาจเป็นการแก้ซ้ำ/แบ็กพอร์ต) และ `c8ca29bd`/`986f322e` เรื่อง symlink ใกล้เคียงกัน → ตรวจซ้ำก่อนนับเป็นคู่อิสระ
- แก้ซอร์สหลายไฟล์: `831c8f09` 4 ไฟล์, `ecb99836` 3 ไฟล์ ที่เหลือ 1 ไฟล์
- **ความเสี่ยงปนเปื้อน (contamination):** click อยู่ในชุดฝึก mutation (tasks_v4: ฟังก์ชันที่ commit `600d7720` ของ click) และโค้ด "หลังแก้" ของคู่เหล่านี้น่าจะอยู่ในเวอร์ชันล่าสุดที่เป็นแหล่งของชุดฝึก → ใช้ click เป็นชุดวัดจริงวัดได้แค่การจดจำ/ใกล้เคียงกับที่เห็นแล้ว ไม่ใช่ความสามารถทั่วไป; ชุดวัดควรมาจาก repo ที่ไม่อยู่ในชุดฝึก (เช่น httpx; ชุด tasks_v4 มี flask, click, requests เท่านั้น) และยังต้องพิจารณาว่าโมเดลฐานอาจเคยเห็น repo สาธารณะเหล่านี้ตอนก่อนฝึก (UNVERIFIED)
- แนวทาง: คงคู่ click ไว้เป็นชุดอ้างอิงเชิงเปรียบเทียบเท่านั้น ติดป้าย "ปนเปื้อนกับชุดฝึก"; การรัน httpx (ไม่อยู่ในชุดฝึก) ยังไม่ได้ทำ (NOT RUN)
- สถานะ: การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก O (2026-12-26 12:14 ไทย) — รัน httpx ครั้งแรกใช้ไม่ได้ (ไม่มี pytest ใน venv) และแก้ข้อความของภาคผนวก M

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผล terminal ที่ผู้ใช้วางจาก pocketlinux; Claude ไม่ได้รันเอง; ไม่มี push

httpx รอบที่ 1 (clone `encode/httpx` 1,529 commit; `verify-repairs --max-commits 500 --limit 40 --timeout-seconds 180`; venv `~/venv_httpx`):
- ผลสรุป: UNVERIFIED 40/40 (`tests still fail after fix` 34, `no test files in fix commit` 6); ไฟล์ผล `~/real_fix_verify_httpx_20261226.json` 46,238 byte sha256 `767ca20ce95e264d784bd1e9da391a7bae985b2d3f4147d7259f93fbc9cf8a04`
- สาเหตุจากท้าย log ของ 3 รายการแรก: `/home/pocketlinux/venv_httpx/bin/python: No module named pytest` → ขั้นติดตั้งแพ็กเกจใน venv ไม่สำเร็จหรือไม่ได้รัน (ไม่ทราบ: ผลของคำสั่ง pip ไม่ได้ถูกวาง) → ผลรอบนี้เป็นความล้มเหลวของสภาพแวดล้อม ไม่ใช่ข้อมูลเกี่ยวกับ commit เหล่านั้น: **ใช้ไม่ได้ (INVALID RUN)** และข้อความก่อนหน้าของ Claude ที่เดาว่าเป็นเรื่อง dependency เวอร์ชันเก่าไม่ถูกต้อง
- ข้อบกพร่องของตัวยืนยัน (ข้อสังเกตจากพฤติกรรม ไม่ได้แก้โค้ด): ตัวยืนยันถือ returncode 1 เป็น "เทสต์ล้ม" แต่ `python -m pytest` ที่ไม่พบโมดูลก็จบด้วย returncode 1 เช่นกัน → fail-before อาจเกิดจากสภาพแวดล้อมได้ ต้องตรวจเสมอว่า log ล้มเพราะ assertion จริง ไม่ใช่ข้อผิดพลาดของ interpreter

แก้ข้อความภาคผนวก M (ข้อความเดิมคงไว้):
- ที่ระบุว่า "ล้มก่อนแก้ด้วย assertion ทั้งหมด (NEWSYM 0)" ไม่ถูกต้อง: สคริปต์สรุปใช้ป้าย `assert` เป็นค่าเริ่มต้นของทุกกรณีที่ไม่พบข้อความ `cannot import name` จึงยังไม่ยืนยันว่าล้มด้วย assertion จริง
- ในรอบ click `pytest` 8.3.5 มีอยู่ในสภาพแวดล้อม (ตรวจจากผลที่ผู้ใช้วาง) จึงน่าจะเป็นการล้มของเทสต์จริง แต่ยังไม่ได้ตรวจท้าย log ของ 28 คู่ (UNVERIFIED)

สถานะ: ผลซ่อมจริงของ httpx ในเครื่องนี้: NOT RUN (รอบแรกใช้ไม่ได้); click 28 คู่ ยังไม่ผ่านการตรวจท้าย log; การฝึก NOT RUN; Model capability UNVERIFIED

## ภาคผนวก P (2026-12-26 12:58 ไทย) — httpx รอบที่ 3 (ใช้ได้) และตรวจท้าย log ของ click/httpx

เพิ่มต่อท้าย ไม่แก้ข้อความด้านบน ที่มา: ผล terminal ที่ผู้ใช้วางจาก pocketlinux; Claude ไม่ได้รันเอง; ไม่แก้ repo ไม่ push

การเตรียมเครื่อง: `~/venv_httpx` สร้างมาไม่มี pip (`No module named pip`; ไม่มี `ensurepip`) → ผู้ใช้ติดตั้งแพ็กเกจเข้า venv ด้วย pip ของระบบ (`python3 -m pip --python ~/venv_httpx/bin/python install --only-binary=:all: …`) สำเร็จ: pytest 9.2.0, anyio 4.16.0, trio 0.35.0, httpcore 1.0.9, h11 0.16.0 ฯลฯ; ตรวจ `import pytest,anyio,trio` ได้ `deps ok`; (รอบ click ใช้ pytest 8.3.5 ของระบบ — สองรอบใช้เครื่องมือคนละเวอร์ชัน); Python 3.13.5; รอบที่ 1 และ 2 ของ httpx = INVALID RUN (ไม่มี pytest)

httpx รอบที่ 3 (`verify-repairs --repo ~/repos/httpx --max-commits 500 --limit 40 --timeout-seconds 180`): ไฟล์ผล `~/real_fix_verify_httpx_run3_20261226.json` 72,377 byte sha256 `e8ff0249daefb9d1d38685cbc832e8d4f395bca9b9123c085df7f7ce8f202867`
- ผลรวม: VERIFIED_REPAIR 14, UNVERIFIED 8, ENVIRONMENT_BLOCKED 18 (รวม 40; ชนเพดาน limit)
- ENVIRONMENT_BLOCKED 18: ขาดโมดูล `cgi` 5 (โมดูลถูกลบใน Python 3.13), `rfc3986` 3, `hstspreload` 1, และ pytest collection error rc=4 9 → สาเหตุเกี่ยวกับ Python 3.13/แพ็กเกจรุ่นเก่า ไม่ใช่ผลของข้อมูล; ยังไม่ได้ตรวจ 9 รายการ rc=4 (UNVERIFIED)
- 14 คู่ที่ผ่าน: ท้าย log ก่อนแก้ทุกคู่มีสรุป `N failed` และไม่มีข้อความ import error; 9 คู่มี AssertionError/assert ในท้าย log, 5 คู่ไม่มีข้อความ assertion ที่เห็น (มีแค่สรุปล้ม)
- หัวข้อ 14 คู่ (hash 8 ตัว; ซอร์ส 1 ไฟล์ ยกเว้น `1e110964` 2 ไฟล์): 49d74a2e Clarified error when header value is None; 7c0cda15 Improve InvalidURL error message; a7092af2 Resolve queryparam quoting; 6d852d31 Fix client.send() timeout new Request instance; 99cba6ac Fix RFC 2069 mode digest authentication; 3b9060ee Fix environment proxies; 1e110964 Fixed iter_text adding an empty string; e63b6594 Fix encode host; 18d7721c Use Mozilla documentation instead of httpst…; a682f6f1 Fix exception suppression in asgi transport; ee432c0d Fix for gen-delims escaping behaviour in path; 9ae170a9 Fix optional percent encoding behaviour; 15d09a3b fix: NO_PROXY should support IPv4, IPv6 and…; 060e50b4 Error if missing version arguments
- จัดกลุ่มตามหัวข้อ (การเดา): น่าจะเป็นบั๊ก 10 (a7092af2, 6d852d31, 99cba6ac, 3b9060ee, 1e110964, e63b6594, a682f6f1, ee432c0d, 9ae170a9, 15d09a3b); ปรับข้อความ error/พฤติกรรม 3 (49d74a2e, 7c0cda15, 060e50b4); ไม่ใช่โค้ดเชิงบั๊ก 1 (18d7721c — ลิงก์เอกสาร) → ควรตัดออกหรือตรวจเอง
- เปรียบเทียบกับ v6 (miner 19 ธ.ค.): `49d74a2e` และ `e63b6594` ตรงกับหัวข้อที่ miner ยืนยันไว้ก่อนหน้า (การยืนยันซ้ำในสภาพแวดล้อมต่างกัน แต่ไม่ใช่แซนด์บ็อกซ์)

การตรวจท้าย log ของ click (ไฟล์ผล sha256 `f6c0f3ad…4535` ตรงเดิม): 28 คู่ที่ผ่าน — 24 คู่มีทั้ง assert ในท้าย log และสรุป `N failed`, 4 คู่มีสรุป `N failed` อย่างเดียว; ไม่พบ import error ใน 28 คู่ → แก้ข้อความภาคผนวก M/O: ยืนยันว่าล้มจริงก่อนแก้ทุกคู่ตามข้อความท้าย log (ขอบเขต: เฉพาะส่วนท้ายของ log เท่านั้น); ยังไม่แยกบั๊ก/ฟีเจอร์ด้วยการอ่านโค้ด

สถานะรวมของชุดวัดซ่อมจริง (host-executed, self-reported, ยังไม่ได้รันซ้ำอิสระหรือในแซนด์บ็อกซ์): httpx 14 (ไม่อยู่ในชุดฝึก; ใช้เป็นชุดวัดหลัก), click 28 (ปนเปื้อนกับชุดฝึก; ใช้อ้างอิง); การฝึก NOT RUN; Model capability UNVERIFIED
