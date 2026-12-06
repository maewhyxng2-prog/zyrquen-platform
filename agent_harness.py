import os
import sys
import subprocess
import tempfile
import shutil
import hashlib
import json
from zyrquen_core.providers.openai_adapter import OpenAIAdapter

def run_repair(case_name, provider_name="openai"):
    case_dir = f"benchmarks/cases/{case_name}"
    evidence_dir = "evidence/agent_runs"
    os.makedirs(evidence_dir, exist_ok=True)
    evidence_path = os.path.join(evidence_dir, f"{case_name}_run.json")
    
    evidence = {
        "case": case_name, "verdict": "FAIL", "exit_code": 1,
        "provider": provider_name, "raw_llm_response": "", 
        "extracted_patch": "", "test_log": "Failed to run.",
        "prompt_sha256": "", "patch_sha256": ""
    }

    try:
        # 1. เลือก Provider (Adapter Pattern)
        if provider_name == "openai":
            provider = OpenAIAdapter()
        else:
            raise ValueError(f"Provider '{provider_name}' not supported yet.")

        # 2. อ่าน Fixture
        repo_dir = os.path.join(case_dir, "repo")
        buggy_code = ""
        target_filename = ""
        for file in os.listdir(repo_dir):
            if file.endswith(".py"):
                target_filename = file
                with open(os.path.join(repo_dir, file), "r") as f: buggy_code += f.read()
        with open(os.path.join(case_dir, "tests", "test_public.py"), "r") as f: test_code = f.read()

        # 3. เรียก LLM ผ่าน Adapter
        print(f"🧠 Calling LLM Provider: {provider_name}...")
        result = provider.generate_patch(buggy_code, test_code)
        
        evidence["raw_llm_response"] = result["raw_response"]
        evidence["extracted_patch"] = result["extracted_patch"]
        evidence["patch_sha256"] = hashlib.sha256(result["extracted_patch"].encode()).hexdigest()

        # 4. รันใน Sandbox
        print("🧪 Running Sandbox...")
        with tempfile.TemporaryDirectory() as sandbox:
            sandbox_case = os.path.join(sandbox, case_name)
            shutil.copytree(case_dir, sandbox_case)
            with open(os.path.join(sandbox_case, "repo", target_filename), "w") as f: f.write(result["extracted_patch"])

            env = os.environ.copy()
            env["PYTHONPATH"] = os.path.abspath(sandbox_case)
            res = subprocess.run([sys.executable, "-m", "pytest", "-q", os.path.join(sandbox_case, "tests", "")], capture_output=True, text=True, env=env)
            
            evidence["exit_code"] = res.returncode
            evidence["test_log"] = res.stdout + res.stderr
            evidence["verdict"] = "PASS" if res.returncode == 0 else "FAIL"

    except Exception as e:
        print(f"❌ Harness Exception: {e}")
        evidence["test_log"] = f"HARNESS_ERROR: {str(e)}"
        
    finally:
        with open(evidence_path, "w") as f:
            json.dump(evidence, f, indent=2)
        print(f"📄 Evidence saved to {evidence_path}")

if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(1)
    # รับชื่อ Case และชื่อ Provider (Default: openai)
    prov = sys.argv[2] if len(sys.argv) > 2 else "openai"
    run_repair(sys.argv[1], prov)
