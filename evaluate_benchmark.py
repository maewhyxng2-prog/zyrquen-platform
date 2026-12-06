import subprocess
import sys
import os

def evaluate_case(case_name):
    case_dir = f"benchmarks/cases/{case_name}"
    print(f"--- Evaluating {case_name} ---")
    
    # ตั้งค่า PYTHONPATH เพื่อให้ import repo.calculator ทำงานได้
    env = os.environ.copy()
    env["PYTHONPATH"] = os.path.abspath(case_dir)
    
    print("1. Running Public & Hidden Tests...")
    # รันทั้ง test_public.py และ test_hidden.py
    test_cmd = [sys.executable, "-m", "pytest", "-q", f"{case_dir}/tests/"]
    result = subprocess.run(test_cmd, capture_output=True, text=True, env=env)
    
    # แสดงผลลัพธ์
    print(result.stdout)
    if result.stderr:
        print(result.stderr)

    # ตัดสินผลจาก Exit Code (กฎเหล็ก: 0 คือผ่าน, อื่นๆ คือไม่ผ่าน)
    if result.returncode == 0:
        print("✅ Verdict: PASS (Public and Hidden tests passed)")
        return "PASS"
    else:
        print("❌ Verdict: FAIL (Syntax Error, Logic Error, or Regression detected)")
        return "FAIL"

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python evaluate_benchmark.py <case_name>")
        sys.exit(1)
    
    case_name = sys.argv[1]
    evaluate_case(case_name)
