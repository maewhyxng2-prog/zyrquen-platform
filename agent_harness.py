import os
import sys
import subprocess
import tempfile
import shutil
import hashlib
import json
import re
from openai import OpenAI

# ตรวจสอบ API Key
API_KEY = os.getenv("OPENAI_API_KEY")
if not API_KEY:
    print("❌ Error: OPENAI_API_KEY environment variable is not set.")
    sys.exit(1)

client = OpenAI(api_key=API_KEY)

def extract_code_from_markdown(text):
    match = re.search(r'```python\n(.*?)```', text, re.DOTALL)
    if match:
        return match.group(1).strip()
    return text.strip()

def run_real_llm_repair(case_name):
    case_dir = f"benchmarks/cases/{case_name}"
    if not os.path.exists(case_dir):
        print(f"❌ Error: Case directory {case_dir} not found.")
        return

    print(f"🤖 [Real LLM] Starting repair for: {case_name}")
    
    repo_dir = os.path.join(case_dir, "repo")
    test_file = os.path.join(case_dir, "tests", "test_public.py")
    
    buggy_code = ""
    target_filename = ""
    for file in os.listdir(repo_dir):
        if file.endswith(".py"):
            target_filename = file
            with open(os.path.join(repo_dir, file), "r") as f:
                buggy_code += f.read()
                
    with open(test_file, "r") as f:
        test_code = f.read()

    # ใช้การต่อ String ปกติเพื่อเลี่ยงปัญหา Triple Quotes
    prompt = "You are an expert AI programmer.\n"
    prompt += "Fix the bug in the following Python code so that it passes the provided test.\n\n"
    prompt += "Code to fix:\n"
    prompt += buggy_code + "\n\n"
    prompt += "Test that must pass:\n"
    prompt += test_code + "\n\n"
    prompt += "Respond ONLY with the corrected Python code. Do not include any explanations, markdown formatting, or test code in your response.\n"
    
    print("🧠 Calling Real OpenAI API...")
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        raw_response = response.choices[0].message.content
        patch_code = extract_code_from_markdown(raw_response)
        print("✅ Received patch from LLM.")
    except Exception as e:
        print(f"❌ API Error: {e}")
        return

    print("🧪 Testing patch in Isolated Sandbox...")
    with tempfile.TemporaryDirectory() as sandbox_dir:
        sandbox_case = os.path.join(sandbox_dir, case_name)
        shutil.copytree(case_dir, sandbox_case)
        
        target_path = os.path.join(sandbox_case, "repo", target_filename)
        with open(target_path, "w") as f:
            f.write(patch_code)

        env = os.environ.copy()
        env["PYTHONPATH"] = os.path.abspath(os.path.join(sandbox_case))
        
        test_cmd = [sys.executable, "-m", "pytest", "-q", os.path.join(sandbox_case, "tests", "")]
        result = subprocess.run(test_cmd, capture_output=True, text=True, env=env)
        
        is_success = (result.returncode == 0)
        verdict = "PASS" if is_success else "FAIL"
        
        evidence = {
            "case": case_name,
            "model": "gpt-4o-mini",
            "verdict": verdict,
            "exit_code": result.returncode,
            "raw_llm_response": raw_response,
            "extracted_patch": patch_code,
            "test_log": result.stdout + result.stderr,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "patch_sha256": hashlib.sha256(patch_code.encode()).hexdigest()
        }
        
        os.makedirs("evidence/agent_runs", exist_ok=True)
        evidence_path = f"evidence/agent_runs/{case_name}_run.json"
        with open(evidence_path, "w") as f:
            json.dump(evidence, f, indent=2)
            
        if is_success:
            print(f"🏆 SUCCESS: LLM generated a verified repair for {case_name}!")
        else:
            print(f"❌ FAIL: LLM patch failed the tests.")
            print(result.stdout)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python agent_harness.py <case_name>")
        sys.exit(1)
    run_real_llm_repair(sys.argv[1])
