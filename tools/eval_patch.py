import json, os, sys, subprocess, difflib, argparse
ap=argparse.ArgumentParser()
ap.add_argument('--tasks',default='data/repo_tasks/tasks_v4_unseen.jsonl')
ap.add_argument('--pred',default='')
ap.add_argument('--repos',default=os.path.expanduser('~/repos'))
ap.add_argument('--limit',type=int,default=0)
ap.add_argument('--gold',action='store_true')
a=ap.parse_args()
rows=[json.loads(l) for l in open(a.tasks)]
if a.limit: rows=rows[:a.limit]
pred={}
if a.pred:
 for l in open(a.pred):
  r=json.loads(l); pred[r['sha256']]=r
def broken_of(r): return r['task'].split('\n',1)[1].rsplit('\nRegression test:',1)[0]
def apply_patch(broken,patch):
 lines=broken.splitlines()
 for l in patch.splitlines():
  if l.startswith('-') and not l.startswith('---'):
   old=l[1:]
   if old in lines: lines[lines.index(old)]='\0REMOVE'
  elif l.startswith('+') and not l.startswith('+++'):
   new=l[1:]
   if '\0REMOVE' in lines: lines[lines.index('\0REMOVE')]=new
   else: lines.append(new)
 return '\n'.join(x for x in lines if x!='\0REMOVE')
passed=applied=0
for i,r in enumerate(rows,1):
 broken=broken_of(r)
 if a.gold:
  patch='\n'.join(difflib.unified_diff(broken.splitlines(),r['code'].splitlines(),lineterm='',n=1))
  fixed=apply_patch(broken,patch)
 elif r['sha256'] in pred:
  p=pred[r['sha256']]
  fixed=p.get('fixed_code') or apply_patch(broken,p.get('patch',''))
 else:
  print(i,r['repo'],r['function'],'NO_PRED'); continue
 base=os.path.join(a.repos,r['repo']); path=os.path.join(base,r['file'])
 orig=open(path).read()
 if r['code'] not in orig:
  print(i,r['repo'],r['function'],'CODE_NOT_FOUND'); continue
 applied+=1
 open(path,'w').write(orig.replace(r['code'],fixed,1))
 deps=':'.join(os.path.join(a.repos,x,'src') for x in ('click','flask','requests'))
 env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=base+':'+base+'/src:'+deps)
 sel=r['function'].split('.')[-1]
 try:
  p=subprocess.run([sys.executable,'-m','pytest',r['test_file'],'-q','-x','-p','no:cacheprovider','--tb=no','-k',sel],cwd=base,capture_output=True,text=True,timeout=60,env=env)
  if p.returncode==5:
   p=subprocess.run([sys.executable,'-m','pytest',r['test_file'],'-q','-x','-p','no:cacheprovider','--tb=no'],cwd=base,capture_output=True,text=True,timeout=60,env=env)
  ok=p.returncode==0
 except subprocess.TimeoutExpired:
  ok=False
 finally:
  open(path,'w').write(orig)
 passed+=ok
 print(i,r['repo'],r['function'],'PASS' if ok else 'FAIL','score',passed,'/',i,flush=True)
print('FINAL',passed,'/',len(rows),'applied',applied)
