"""Run all CPU-only experiment audits and previews.
No GPU, no torch, no training. Child scripts write no files.
Run: python3 scripts/experiments/run-all-cpu-audits.py
"""
import subprocess, sys
from pathlib import Path
SCRIPTS=[
 'audit-code-repair-dataset.py',
 'preview-targeted2-selection.py',
 'audit-diag27-coverage.py',
 'audit-family-patterns.py',
 'preview-uncovered-pattern-selection.py',
 'preview-all40-family-selection.py',
 'audit-validation-patterns.py',
 'audit-signature-lengths.py',
]
def main():
    root=Path(__file__).resolve().parents[2]
    failed=[]
    for name in SCRIPTS:
        path=root/'scripts/experiments'/name
        p=subprocess.run([sys.executable,str(path)],cwd=str(root),text=True,capture_output=True,timeout=60)
        status='PASS' if p.returncode==0 else 'FAIL'
        print('CPU_AUDIT',name,status,'exit',p.returncode)
        if p.returncode!=0:
            failed.append(name)
            print(p.stdout[-2000:])
            print(p.stderr[-2000:])
    print('CPU_AUDITS_TOTAL',len(SCRIPTS),'FAILED',len(failed),failed)
    print('RUN_ALL_CPU_AUDITS_DONE CPU_ONLY NO_TRAINING')
    raise SystemExit(1 if failed else 0)
if __name__=='__main__': main()
