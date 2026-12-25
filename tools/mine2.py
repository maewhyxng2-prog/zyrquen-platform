import os,sys,ast,json,hashlib,subprocess,random,re,shutil,math
BASE=os.path.expanduser('~/repos');PAR=os.path.expanduser('~/repos_par')
DATA=os.path.expanduser('~/zyrquen-platform/data/repo_tasks')
ENV=dict(os.environ,PYTHONDONTWRITEBYTECODE='1')
def main_ev(repo): return os.path.join(DATA,'evidence_termux_'+repo+'.jsonl')
def shard_ev(repo,w): return os.path.join(DATA,'evidence_termux_%s_w%d.jsonl'%(repo,w))
def key_of(r): return hashlib.sha256((r['repo']+r['function']+r['broken_code']).encode()).hexdigest()
def merge(repo,nw):
 seen=set();main=main_ev(repo)
 if os.path.exists(main):
  for l in open(main): seen.add(key_of(json.loads(l)))
 added=verified=0
 for w in range(nw):
  sp=shard_ev(repo,w)
  if not os.path.exists(sp): continue
  for l in open(sp):
   r=json.loads(l);k=key_of(r)
   if k in seen: continue
   seen.add(k);open(main,'a').write(json.dumps(r)+'\n');added+=1;verified+=bool(r.get('verified_pair'))
  os.remove(sp)
 print('MERGED added',added,'verified',verified,'evidence_total',len(seen),flush=True)
def parent(repo,total,nw):
 os.makedirs(PAR,exist_ok=True);per=math.ceil(total/nw);procs=[]
 for w in range(nw):
  dst=os.path.join(PAR,'%s_w%d'%(repo,w))
  shutil.copytree(os.path.join(BASE,repo),dst,ignore=shutil.ignore_patterns('.git','__pycache__','*.pyc'),dirs_exist_ok=True)
  log=open(os.path.expanduser('~/log_%s_w%d.txt'%(repo,w)),'w')
  p=subprocess.Popen([sys.executable,os.path.abspath(__file__),repo,str(per),'--worker',str(w),str(nw)],stdout=log,stderr=subprocess.STDOUT)
  procs.append(p);print('worker',w,'pid',p.pid,'limit',per,flush=True)
 for p in procs: p.wait()
 merge(repo,nw)
PATTERNS=[('return ','return None # ','return'),('True','False','constant'),('False','True','constant'),(' == ',' != ','compare'),(' != ',' == ','compare'),(' >= ',' < ','compare'),(' <= ',' > ','compare'),(' > ',' < ','compare'),(' < ',' > ','compare'),(' is not ',' is ','compare'),(' is ',' is not ','compare'),(' and ',' or ','logic'),(' or ',' and ','logic'),(' not ',' ','logic'),(' += ',' -= ','operator'),(' -= ',' += ','operator'),(' + ',' - ','operator'),(' - ',' + ','operator'),(' * ',' / ','operator'),(' / ',' * ','operator')]
def mutations(code):
 out=[];seen=set()
 for a,b,k in PATTERNS:
  for m in list(re.finditer(re.escape(a),code))[:3]:
   br=code[:m.start()]+b+code[m.start()+len(a):]
   if br in seen: continue
   try: ast.parse(br);out.append((br,k));seen.add(br)
   except SyntaxError: pass
 for m in list(re.finditer(r'\b(\d+)\b',code))[:3]:
  for d in (1,-1):
   v=int(m.group(1))+d
   if v<0: continue
   br=code[:m.start()]+str(v)+code[m.end():]
   if br in seen: continue
   try: ast.parse(br);out.append((br,'offby'));seen.add(br)
   except SyntaxError: pass
 return sorted(out,key=lambda x:{'return':0,'constant':1,'compare':2,'logic':3,'operator':4,'offby':5}.get(x[1],99))
def worker(repo,limit,w,nw):
 base=os.path.join(PAR,'%s_w%d'%(repo,w));deps=':'.join(os.path.join(BASE,r,'src') for r in ('click','flask','requests'));env=dict(ENV,PYTHONPATH=base+':'+os.path.join(base,'src')+':'+deps)
 try: commit=subprocess.check_output(['git','-C',os.path.join(BASE,repo),'rev-parse','HEAD'],text=True).strip()
 except Exception: commit='unknown'
 tests={}
 for root,dirs,files in os.walk(base):
  if '/.git' in root: continue
  for fn in files:
   if fn.endswith('.py') and (fn.startswith('test_') or '/tests/' in root+'/'):
    p=os.path.join(root,fn);tests[os.path.relpath(p,base)]=open(p,errors='ignore').read()
 rows=[]
 for root,dirs,files in os.walk(base):
  if '/.git' in root or '/tests' in root: continue
  for fn in files:
   if not fn.endswith('.py') or fn.startswith('test_'): continue
   p=os.path.join(root,fn);rel=os.path.relpath(p,base)
   if rel.split('/')[0] in ('docs','examples'): continue
   src=open(p,errors='ignore').read()
   try: tree=ast.parse(src)
   except Exception: continue
   def walk(node,prefix=''):
    for ch in ast.iter_child_nodes(node):
     if isinstance(ch,ast.ClassDef): yield from walk(ch,prefix+ch.name+'.')
     elif isinstance(ch,(ast.FunctionDef,ast.AsyncFunctionDef)): yield prefix+ch.name,ch
   for qual,node in walk(tree):
    code=ast.get_source_segment(src,node)
    if not code or len(code)>1500: continue
    refs=sorted([t for t,txt in tests.items() if node.name in txt],key=lambda t:-tests[t].count(node.name))
    if refs: rows.append({'repo':repo,'commit':commit,'file':rel,'function':qual,'code':code,'test_files':refs})
 print('w%d'%w,len(rows),'candidates',flush=True);random.Random(91).shuffle(rows);cache={}
 def run_pytest(test,sel):
  args=[sys.executable,'-m','pytest',test,'-q','-x','-p','no:cacheprovider','--tb=no']
  if sel: args+=['-k',sel]
  return subprocess.run(args,cwd=base,capture_output=True,text=True,timeout=60,env=env)
 def orig_pass(test,sel):
  key=(test,sel)
  if key not in cache:
   try: p=run_pytest(test,sel)
   except subprocess.TimeoutExpired: cache[key]=(False,sel);return cache[key]
   if p.returncode==5 and sel: return orig_pass(test,'')
   cache[key]=(p.returncode==0,sel)
  return cache[key]
 outp=shard_ev(repo,w);seen=set()
 for path in (main_ev(repo),outp):
  if os.path.exists(path):
   for l in open(path): seen.add(key_of(json.loads(l)))
 task_texts={}
 for l in open(os.path.join(DATA,'tasks_v3.jsonl')):
  r=json.loads(l);task_texts.setdefault((r['repo'],r['function']),[]).append(r['task'])
 rows.sort(key=lambda r:(r['repo'],r['function']) in task_texts)
 rows=[r for i,r in enumerate(rows) if i%nw==w]
 print('w%d'%w,'already',len(seen),'shard',len(rows),flush=True)
 tried=verified=0;buf=[]
 def flush_buf():
  nonlocal buf
  if buf:
   with open(outp,'a') as f:
    for x in buf: f.write(json.dumps(x)+'\n')
   buf=[]
 for r in rows:
  if tried>=limit: break
  path=os.path.join(base,r['file']);orig=open(path).read()
  if r['code'] not in orig: continue
  sel0=r['function'].split('.')[-1];test=None;selector=''
  for t in r['test_files']:
   ok,sel=orig_pass(t,sel0)
   if ok: test=t;selector=sel;break
  if test is None: continue
  for broken,kind in mutations(r['code']):
   if tried>=limit: break
   key=hashlib.sha256((r['repo']+r['function']+broken).encode()).hexdigest()
   if key in seen: continue
   if any(broken in tt for tt in task_texts.get((r['repo'],r['function']),[])): continue
   seen.add(key);tried+=1;open(path,'w').write(orig.replace(r['code'],broken,1))
   try:
    p=run_pytest(test,selector);fail=p.returncode!=0;msg=(p.stdout+p.stderr)[-800:]
   except subprocess.TimeoutExpired: fail=True;msg='TIMEOUT'
   finally: open(path,'w').write(orig)
   verified+=fail
   buf.append({**r,'broken_code':broken,'bug_family':kind,'test_file':test,'test_selector':selector,'worker':w,'original_test_pass':True,'mutated_test_fail':fail,'failure_message':msg,'verified_pair':fail})
   print('w%d'%w,tried,r['repo'],r['function'],kind,'VERIFIED' if fail else 'still_pass','total',verified,'rate',round(verified*100/tried),'%',flush=True)
   if tried%10==0: flush_buf();print('w%d checkpoint'%w,tried,flush=True)
 flush_buf();print('w%d DONE tried'%w,tried,'verified',verified,flush=True)
if __name__=='__main__':
 repo=sys.argv[1];total=int(sys.argv[2]) if len(sys.argv)>2 else 100
 if '--worker' in sys.argv:
  i=sys.argv.index('--worker');worker(repo,total,int(sys.argv[i+1]),int(sys.argv[i+2]))
 else: parent(repo,total,int(sys.argv[3]) if len(sys.argv)>3 else 4)
