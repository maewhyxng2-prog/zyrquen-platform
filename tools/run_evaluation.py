import subprocess
import sys
import hashlib
import os

EVIDENCE_DIR = "evidence"
LOG_FILE = os.path.join(EVIDENCE_DIR, "evaluation_run.log")
EXIT_FILE = os.path.join(EVIDENCE_DIR, "evaluation_run.exitcode")
SHA_FILE = os.path.join(EVIDENCE_DIR, "evaluation_run.log.sha256")

def main():
    os.makedirs(EVIDENCE_DIR, exist_ok=True)
    
    # รันเทสต์ที่เรามีจริงและผ่านแล้ว
    cmd = [
        sys.executable, "-m", "pytest", "-q",
        "python_core/tests/test_r1_attr_kwarg_diagnosis.py",
        "python_core/tests/test_classify_diagnosis_false_positive.py"
    ]
    
    print(f"Running: {' '.join(cmd)}")
    
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60 # Timeout 60 วินาที
        )
        stdout = result.stdout
        stderr = result.stderr
        exit_code = result.returncode
    except subprocess.TimeoutExpired:
        stdout = ""
        stderr = "ERROR: Evaluation timed out after 60 seconds"
        exit_code = 124 # Standard timeout exit code
        
    # รวม Log
    full_log = f"--- STDOUT ---\n{stdout}\n--- STDERR ---\n{stderr}\n"
    
    # เขียน Log
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        f.write(full_log)
        
    # เขียน Exit Code
    with open(EXIT_FILE, "w", encoding="utf-8") as f:
        f.write(str(exit_code))
        
    # คำนวณ SHA-256 ของ Log
    sha256_hash = hashlib.sha256(full_log.encode('utf-8')).hexdigest()
    with open(SHA_FILE, "w", encoding="utf-8") as f:
        f.write(f"{sha256_hash}  {LOG_FILE}\n")
        
    print(f"Evaluation finished with Exit Code: {exit_code}")
    print(f"Log saved to: {LOG_FILE}")
    print(f"SHA-256: {sha256_hash}")
    
    if exit_code != 0:
        sys.exit(exit_code)

if __name__ == "__main__":
    main()
