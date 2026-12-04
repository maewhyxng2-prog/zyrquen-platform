# ZYRQUEN V2 — ONE-SHOT GPU RESUME FROM CHECKPOINT 10056
# เซลล์เดียว: ตรวจไฟล์ -> ตรวจ GPU/CUDA -> สำรองลง Drive -> รันต่อเนื่อง
# หมายเหตุ: Pipeline จริงต้องมี source/model runtime ที่ /content/zq ด้วย

from pathlib import Path
from datetime import datetime, timezone
import hashlib, json, os, shutil, sys, time, zipfile

from google.colab import drive, files

# -----------------------------
# CONFIG (ปรับได้เฉพาะ resource quota)
# -----------------------------
ZIP_NAME = "ZYRQUEN_RESUME_FROM_10056_verified.zip"
ZIP_SHA256_EXPECTED = "fef4bb6f6f9c0d58f029ba9a73818d951bbcb3b57077f74460d465a997eaa3f6"
CHECKPOINT_NAME = "v2_exp_from10026_step10056.json.gz"
CHECKPOINT_SHA256_EXPECTED = "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f"
CHECKPOINT_SIZE_EXPECTED = 961459

# Pipeline มี guardrail ของตัวเอง: <=500 steps/experiment, <=4 batch, seq_len <=256
STAGE_STEPS = 10
MAX_EXPERIMENT_STEPS = 100
BATCH_SIZE = 2
MAX_ONE_SHOT_RUNS = 100
MIN_FREE_GB = 2.0

ZIP_PATH = Path("/content") / ZIP_NAME
EXTRACT_DIR = Path("/content/zyrquen_resume_10056")
PIPE_DIR = Path("/tmp/zq_coding_pipeline_v2")
REPO_DIR = Path("/content/zq")
DRIVE_ROOT = Path("/content/drive/MyDrive")
DRIVE_BACKUP = DRIVE_ROOT / "ZYRQUEN_BACKUP"
DRIVE_PIPELINE = DRIVE_BACKUP / "coding_pipeline_v2_continuous"
DRIVE_CHECKPOINT = DRIVE_BACKUP / "coding_exp_step10056_cuda" / "checkpoints"
DRIVE_WORK = DRIVE_PIPELINE / "continuous_cuda"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def fail(message, payload=None):
    report = {
        "status": "STOPPED_BEFORE_TRAINING",
        "training_started": False,
        "reason": message,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    }
    if payload:
        report.update(payload)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise RuntimeError(message)


def copy_read_only_verified(src: Path, dst: Path, expected_sha256: str | None = None):
    """Copy only if destination is absent; never overwrite a protected source/destination."""
    src_hash = sha256_file(src)
    if expected_sha256 and src_hash != expected_sha256:
        fail(f"SHA-256 mismatch: {src}", {"actual_sha256": src_hash, "expected_sha256": expected_sha256})
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst_hash = sha256_file(dst)
        if dst_hash != src_hash:
            fail(f"Refusing to overwrite different existing file: {dst}", {"existing_sha256": dst_hash, "source_sha256": src_hash})
        return {"path": str(dst), "sha256": dst_hash, "action": "already_present_verified"}
    shutil.copy2(src, dst)
    dst_hash = sha256_file(dst)
    if dst_hash != src_hash:
        fail(f"Hash changed during backup: {dst}")
    return {"path": str(dst), "sha256": dst_hash, "action": "copied_read_only"}


# 1) รับ ZIP: ใช้ไฟล์ใน /content ก่อน ถ้าไม่มีจึงแสดงปุ่มอัปโหลด
if not ZIP_PATH.is_file():
    print(f"ไม่พบ {ZIP_PATH}; กรุณาอัปโหลด {ZIP_NAME}")
    uploaded = files.upload()
    if ZIP_NAME not in uploaded:
        candidates = list(Path("/content").glob("*.zip"))
        if len(candidates) != 1:
            fail(f"ต้องมีไฟล์ {ZIP_NAME} เพียงไฟล์เดียวใน /content")
        ZIP_PATH = candidates[0]
    else:
        ZIP_PATH = Path("/content") / ZIP_NAME

zip_hash = sha256_file(ZIP_PATH)
if zip_hash != ZIP_SHA256_EXPECTED:
    fail("ZIP SHA-256 ไม่ตรงกับชุดที่ตรวจสอบแล้ว", {"zip": str(ZIP_PATH), "actual_sha256": zip_hash, "expected_sha256": ZIP_SHA256_EXPECTED})

# 2) ตรวจและแตก ZIP ในพื้นที่ใหม่ ไม่แก้ ZIP ต้นฉบับ
if EXTRACT_DIR.exists():
    shutil.rmtree(EXTRACT_DIR)
EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(ZIP_PATH) as z:
    bad = z.testzip()
    if bad is not None:
        fail(f"ZIP เสียหายที่รายการ: {bad}")
    z.extractall(EXTRACT_DIR)

manifest_path = EXTRACT_DIR / "RESUME_MANIFEST.json"
if not manifest_path.is_file():
    fail("ไม่มี RESUME_MANIFEST.json ใน ZIP")
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

checkpoint = EXTRACT_DIR / "CHECKPOINT_10056" / CHECKPOINT_NAME
if not checkpoint.is_file():
    fail("ไม่พบ checkpoint 10056 ใน ZIP")
if checkpoint.stat().st_size != CHECKPOINT_SIZE_EXPECTED:
    fail("ขนาด checkpoint ไม่ตรง", {"actual_size": checkpoint.stat().st_size, "expected_size": CHECKPOINT_SIZE_EXPECTED})
checkpoint_hash = sha256_file(checkpoint)
if checkpoint_hash != CHECKPOINT_SHA256_EXPECTED:
    fail("SHA-256 checkpoint ไม่ตรง", {"actual_sha256": checkpoint_hash, "expected_sha256": CHECKPOINT_SHA256_EXPECTED})

required = [
    EXTRACT_DIR / "CODING_PIPELINE_V2" / "coding_objective.py",
    EXTRACT_DIR / "CODING_PIPELINE_V2" / "gpu_resume_pipeline.py",
    EXTRACT_DIR / "CODING_PIPELINE_V2" / "diverse_clean_train.jsonl",
    EXTRACT_DIR / "CODING_PIPELINE_V2" / "diverse_dataset_manifest.json",
    EXTRACT_DIR / "CODING_PIPELINE_V2" / "standalone_diagnostics_step10056.json",
]
missing = [str(p) for p in required if not p.is_file()]
if missing:
    fail("ไฟล์ Pipeline จำเป็นหาย", {"missing": missing})

# 3) Mount Drive และสำรองไฟล์แบบไม่เขียนทับต้นฉบับ
print("กำลังเชื่อมต่อ Google Drive สำหรับ backup...")
drive.mount("/content/drive", force_remount=False)
if not DRIVE_ROOT.is_dir():
    fail("ไม่พบ /content/drive/MyDrive หลัง mount")

backup_records = []
for src in required:
    backup_records.append(copy_read_only_verified(src, DRIVE_PIPELINE / src.name))
backup_records.append(copy_read_only_verified(checkpoint, DRIVE_CHECKPOINT / CHECKPOINT_NAME, CHECKPOINT_SHA256_EXPECTED))

# สำรอง logs/manifest ที่มีอยู่ใน ZIP; ไม่แตะไฟล์เดิมที่ hash ต่างกัน
for source_dir, dest_dir in [
    (EXTRACT_DIR / "EXPERIMENT_LOGS", DRIVE_BACKUP / "coding_exp_step10056_cuda" / "logs"),
]:
    if source_dir.is_dir():
        for src in sorted(source_dir.iterdir()):
            if src.is_file():
                backup_records.append(copy_read_only_verified(src, dest_dir / src.name))

# สำรอง manifest ของชุดนี้
backup_records.append(copy_read_only_verified(manifest_path, DRIVE_BACKUP / "RESUME_MANIFEST_10056.json"))

# 4) ตรวจ Tesla T4, CUDA, พื้นที่ และ source/model runtime ก่อน import pipeline
try:
    import torch
except Exception as exc:
    fail("นำเข้า PyTorch ไม่ได้", {"error": repr(exc)})

cuda_available = bool(torch.cuda.is_available())
gpu_name = torch.cuda.get_device_name(0) if cuda_available else None
vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3), 2) if cuda_available else 0.0
if not cuda_available:
    fail("CUDA ไม่พร้อมใช้งาน จึงยังไม่เริ่มฝึก", {"gpu_name": gpu_name, "vram_gb": vram_gb})
if "T4" not in gpu_name.upper():
    fail("GPU ไม่ใช่ Tesla T4 ตามเงื่อนไขของงาน", {"gpu_name": gpu_name, "vram_gb": vram_gb})

free_content_gb = shutil.disk_usage("/content").free / (1024 ** 3)
free_drive_gb = shutil.disk_usage(DRIVE_ROOT).free / (1024 ** 3)
if min(free_content_gb, free_drive_gb) < MIN_FREE_GB:
    fail("พื้นที่ว่างไม่พอ", {"content_free_gb": free_content_gb, "drive_free_gb": free_drive_gb})

# Pipeline จริงอ้างอิง source/model runtime ที่ /content/zq; ห้ามเดาหรือ clone source อื่นแทน
runtime_markers = [REPO_DIR / "python_core", REPO_DIR / "v2"]
missing_runtime = [str(p) for p in runtime_markers if not p.exists()]
if missing_runtime:
    fail("ไม่พบ source/model runtime ที่ Pipeline จริงต้องใช้; ยังไม่เริ่มฝึก", {"missing_runtime": missing_runtime, "expected_repo": str(REPO_DIR)})

# 5) ติดตั้งไฟล์ pipeline ไปยัง path ที่โค้ดจริงคาดหวัง
if PIPE_DIR.exists():
    shutil.rmtree(PIPE_DIR)
PIPE_DIR.mkdir(parents=True, exist_ok=True)
for src in (EXTRACT_DIR / "CODING_PIPELINE_V2").iterdir():
    if src.is_file():
        shutil.copy2(src, PIPE_DIR / src.name)

sys.path.insert(0, str(PIPE_DIR))
sys.path.insert(0, str(REPO_DIR))
sys.path.insert(0, str(REPO_DIR / "python_core"))

# 6) ตรวจ compatibility ด้วย loader จริงก่อนให้ controller เริ่ม train
try:
    from tools.resume_v2_lab import verify_and_reload
    compatibility = verify_and_reload(checkpoint, expected_sha256=CHECKPOINT_SHA256_EXPECTED, backend="torch", device="cuda")
except Exception as exc:
    fail("Resume compatibility gate ไม่ผ่าน; ยังไม่เริ่มฝึก", {"error": repr(exc), "checkpoint": str(checkpoint)})

# 7) รัน controller จริงเป็นรอบต่อเนื่อง; checkpoint 10056 ไม่ถูกเขียนทับ
import gpu_resume_pipeline as pipeline
run_reports = []
for run_index in range(1, MAX_ONE_SHOT_RUNS + 1):
    print(f"\n========== GPU RESUME RUN {run_index}/{MAX_ONE_SHOT_RUNS} ==========")
    result = pipeline.run_continuous_controller(
        seed_checkpoint=DRIVE_CHECKPOINT / CHECKPOINT_NAME,
        dataset_jsonl=DRIVE_PIPELINE / "diverse_clean_train.jsonl",
        work_dir=PIPE_DIR / "continuous_cuda",
        drive_dir=DRIVE_WORK,
        stage_steps=STAGE_STEPS,
        max_experiment_steps=MAX_EXPERIMENT_STEPS,
        batch_size=BATCH_SIZE,
        expected_seed_sha256=CHECKPOINT_SHA256_EXPECTED,
    )
    run_reports.append(result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    status = result.get("controller_status")
    if status != "COMPLETED_STAGE_QUOTA":
        break
    if not result.get("training_executed", False) and run_index > 1:
        break

# 8) ตรวจ checkpoint ต้นฉบับอีกครั้ง และบันทึก one-shot report ลง Drive
final_seed_hash = sha256_file(DRIVE_CHECKPOINT / CHECKPOINT_NAME)
source_unchanged = final_seed_hash == CHECKPOINT_SHA256_EXPECTED
final_report = {
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "training_started": any(bool(r.get("training_executed")) for r in run_reports),
    "gpu_name": gpu_name,
    "vram_gb": vram_gb,
    "cuda_available": cuda_available,
    "checkpoint": str(DRIVE_CHECKPOINT / CHECKPOINT_NAME),
    "checkpoint_sha256": final_seed_hash,
    "checkpoint_sha256_expected": CHECKPOINT_SHA256_EXPECTED,
    "source_checkpoint_unchanged": source_unchanged,
    "runs": len(run_reports),
    "last_controller_status": run_reports[-1].get("controller_status") if run_reports else None,
    "run_reports": run_reports,
    "backup_records": backup_records,
    "training_was_not_started_if_any_gate_failed": True,
}
if not source_unchanged:
    final_report["final_verdict"] = "FAIL_SOURCE_CHECKPOINT_CHANGED"
else:
    final_report["final_verdict"] = run_reports[-1].get("final_verdict", "UNKNOWN") if run_reports else "NOT_STARTED"

report_path = DRIVE_WORK / "one_shot_resume_report.json"
report_path.parent.mkdir(parents=True, exist_ok=True)
report_path.write_text(json.dumps(final_report, ensure_ascii=False, indent=2), encoding="utf-8")
print("\n========== ONE-SHOT FINAL REPORT ==========")
print(json.dumps(final_report, ensure_ascii=False, indent=2))
