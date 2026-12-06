import os
import sys
import subprocess
import tempfile
import shutil
import hashlib
import json
import re
from openai import OpenAI

API_KEY = os.getenv("OPENAI_API_KEY")
client = OpenAI(api_key=API_KEY) if API_KEY else None

def extract_code(text):
    match = re.search(r'```python\n(.*?)```', text, re.DOTALL)
    return match.group(1).strip() if match else text.strip()

def run_repair(case_name):
    case_dir = f"benchmarks/cases/{case_name}"
    evidence_dir = "evidence/agent_runs"
    os.makedirs(evidence_dir, exist_ok=True)
    evidence_path = os.path.join(evidence_dir, f"{case_name}_run.json")
    
    # ค่าเริ่มต้น (ถ้าพังกลางทาง จะบันทึกอันนี้)
    evidence = {
        "case": case_name, "verdict": "FAIL", "exit_code": 1,
        "raw_llm_response": "", "extracted_patch": "", "test_log": "Failed to run.",
        "prompt_sha256": "", "patch_sha256": ""
    }

    try:
        if not client:
            raise ValueError("OPENAI_API_KEY is missing in environment.")

        # 1. อ่าน Fixture
        repo_dir = os.path.join(case_dir, "repo")
        buggy_code = ""
        target_filename = ""
        for file in os.listdir(repo_dir):
            if file.endswith(".py"):
                target_filename = file
                with open(os.path.join(repo_dir, file), "r") as f: buggy_code += f.read()
        with open(os.path.join(case_dir, "tests", "test_public.py"), "r") as f: test_code = f.read()

        prompt = f"Fix this code:\n{buggy_code}\nTo pass this test:\n{test_code}\nReturn ONLY code."
        evidence["prompt_sha256"] = hashlib.sha256(prompt.encode()).hexdigest()

        # 2. เรียก LLM (ถ้าพังตรงนี้ มันจะกระโดดไป except)
        print("🧠 Calling LLM...")
        response = client.chat.completions.create(
            model="gpt-4o-mini", messages=[{"role": "user", "content": prompt}], temperature=0
        )
        raw_resp = response.choices[0].message.content
        evidence["raw_llm_response"] = raw_resp
        
        patch = extract_code(raw_resp)
        evidence["extracted_patch"] = patch
        evidence["patch_sha256"] = hashlib.sha256(patch.encode()).hexdigest()

        # 3. รันใน Sandbox
        print("🧪 Running Sandbox...")
        with tempfile.TemporaryDirectory() as sandbox:
            sandbox_case = os.path.join(sandbox, case_name)
            shutil.copytree(case_dir, sandbox_case)
            with open(os.path.join(sandbox_case, "repo", target_filename), "w") as f: f.write(patch)

            env = os.environ.copy()
            env["PYTHONPATH"] = os.path.abspath(sandbox_case)
            res = subprocess.run([sys.executable, "-m", "pytest", "-q", os.path.join(sandbox_case, "tests", "")], capture_output=True, text=True, env=env)
            
            evidence["exit_code"] = res.returncode
            evidence["test_log"] = res.stdout + res.stderr
            evidence["verdict"] = "PASS" if res.returncode == 0 else "FAIL"

    except Exception as e:
        # ถ้า LLM พัง (429, Network error) เราจะจับ Error ไว้และบันทึกเป็นหลักฐาน
        print(f"❌ Harness Exception: {e}")
        evidence["test_log"] = f"HARNESS_ERROR: {str(e)}"
        
    finally:
        # บันทึกหลักฐานเสมอ ไม่ว่าจะพังหรือผ่าน!
        with open(evidence_path, "w") as f:
            json.dump(evidence, f, indent=2)
        print(f"📄 Evidence saved to {evidence_path}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(1)
    run_repair(sys.argv[1])
