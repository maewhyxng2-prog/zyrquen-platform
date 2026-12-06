import subprocess
import sys
import os
import hashlib

CASES_DIR = "benchmarks/cases"
EVIDENCE_DIR = "evidence"
SUMMARY_LOG = os.path.join(EVIDENCE_DIR, "benchmark_summary.log")
SUMMARY_SHA = os.path.join(EVIDENCE_DIR, "benchmark_summary.log.sha256")

def main():
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    
    # หาโฟลเดอร์เคสทั้งหมด
    if not os.path.exists(CASES_DIR):
        print("Error: Cases directory not found.")
        sys.exit(1)
        
    cases = sorted([d for d in os.listdir(CASES_DIR) if os.path.isdir(os.path.join(CASES_DIR, d))])
    
    total_cases = len(cases)
    passed_cases = 0
    report_lines = []

    print(f"--- Running Batch Evaluation for {total_cases} cases ---")
    
    for case in cases:
        print(f"Evaluating {case}...")
        # เรียกใช้ evaluate_benchmark.py ผ่าน subprocess
        cmd = [sys.executable, "evaluate_benchmark.py", case]
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        # เช็กผลลัพธ์จาก Output
        if "✅ Verdict: PASS" in result.stdout:
            passed_cases += 1
            status = "PASS"
        else:
            status = "FAIL"
            
        report_lines.append(f"Case: {case} | Status: {status}")
        # เก็บ Log ยิบย่อยไว้ด้วย
        report_lines.append(result.stdout)
        report_lines.append("-" * 40)

    # สรุปผลรวม
    summary = f"TOTAL: {total_cases} | PASSED: {passed_cases} | FAILED: {total_cases - passed_cases}\n"
    print(f"\n--- {summary.strip()} ---")
    report_lines.insert(0, summary)
    
    # เขียนไฟล์หลักฐาน
    full_log = "\n".join(report_lines)
    with open(SUMMARY_LOG, "w", encoding="utf-8") as f:
        f.write(full_log)
        
    # คำนวณ SHA-256
    sha256_hash = hashlib.sha256(full_log.encode('utf-8')).hexdigest()
    with open(SUMMARY_SHA, "w", encoding="utf-8") as f:
        f.write(f"{sha256_hash}  {SUMMARY_LOG}\n")
        
    print(f"Evidence saved to: {SUMMARY_LOG}")
    print(f"SHA-256: {sha256_hash}")

if __name__ == "__main__":
    main()
