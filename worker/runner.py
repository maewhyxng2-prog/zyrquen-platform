import json
import subprocess
import sys
import time
from pathlib import Path

PROFILES = {
    "node-test": ["npm", "test"],
    "node-build": ["npm", "run", "build"],
    "python-test": ["python3", "-m", "pytest", "-q"],
}
manifest = Path("/workspace/.zyrquen-command.json")
for _ in range(300):
    if manifest.is_file():
        break
    time.sleep(0.1)
else:
    print("WORKER_INPUT_TIMEOUT", flush=True)
    sys.exit(124)
try:
    request = json.loads(manifest.read_text(encoding="utf-8"))
    profile = request.get("profile")
    argv = PROFILES.get(profile)
    if argv is None:
        print("WORKER_PROFILE_REJECTED", flush=True)
        sys.exit(126)
    result = subprocess.run(argv, cwd="/workspace", shell=False, check=False, timeout=600)
    print(f"ZYRQUEN_EXIT_CODE:{result.returncode}", flush=True)
    sys.exit(result.returncode)
except subprocess.TimeoutExpired:
    print("WORKER_COMMAND_TIMEOUT", flush=True)
    sys.exit(124)
except Exception:
    print("WORKER_RUNNER_FAILED", flush=True)
    sys.exit(125)
