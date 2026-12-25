import os, ast, json, hashlib, subprocess, sys, random, re
LIMIT=int(sys.argv[2]) if len(sys.argv)>2 else 100
BASE=os.path.expanduser('~/repos')
for p in ['flask/src','click/src','requests/src']:
    sys.path.insert(0,os.path.join(BASE,p))
ENV={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':':'.join(os.path.expanduser('~/repos/'+r+'/src') for r in ['flask','click','requests'])}
rows=[]
for name in [sys.argv[1]]:
    base=os.path.join(BASE,name)
    commit=subprocess.check_output(['git','-C',base,'rev-parse','HEAD']).decode().strip()
    tests={}
    for root,dirs,files in os.walk(base):
        if '/.git' in root: continue
        for fn in files:
            if fn.endswith('.py') and (fn.startswith('test_') or '/tests/' in root+'/'):
                p=os.path.join(root,fn); tests[os.path.relpath(p,base)]=open(p,errors='ignore').read()
    for root,dirs,files in os.walk(base):
        if '/.git' in root or '/tests' in root: continue
        for fn in files:
            if not fn.endswith('.py') or fn.startswith('test_'): continue
            p=os.path.join(root,fn); rel=os.path.relpath(p,base)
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
                if refs: rows.append({'repo':name,'commit':commit,'file':rel,'function':qual,'code':code,'test_files':refs})
print(len(rows),'candidates',flush=True)
random.Random(91).shuffle(rows)
def mutations(code):
    out=[]
    for a,b,k in [(' == ',' != ','compare'),(' != ',' == ','compare'),(' > ',' < ','compare'),(' < ',' > ','compare'),(' + ',' - ','operator'),(' - ',' + ','operator'),(' and ',' or ','logic'),(' or ',' and ','logic'),('True','False','constant'),('False','True','constant'),('return ','return None # ','return')]:
        if a in code:
            br=code.replace(a,b,1)
            try: ast.parse(br); out.append((br,k))
            except SyntaxError: pass
    m=re.search(r'\b(\d+)\b',code)
    if m:
        br=code[:m.start()]+str(int(m.group(1))+1)+code[m.end():]
        try: ast.parse(br); out.append((br,'offby'))
        except SyntaxError: pass
    return sorted(out,key=lambda x:{'return':0,'constant':1,'compare':2,'logic':3,'operator':4,'offby':5}.get(x[1],99))
cache={}
def orig_pass(base,test):
    if (base,test) not in cache:
        p=subprocess.run([sys.executable,'-m','pytest',test,'-q','-x','-p','no:cacheprovider','--tb=no'],cwd=base,capture_output=True,text=True,timeout=120,env=ENV)
        cache[(base,test)]=p.returncode==0
    return cache[(base,test)]
outp=os.path.expanduser('~/zyrquen-platform/data/repo_tasks/evidence_termux_'+sys.argv[1]+'.jsonl')
seen=set()
if os.path.exists(outp):
    for l in open(outp):
        r=json.loads(l); seen.add(hashlib.sha256((r['repo']+r['function']+r['broken_code']).encode()).hexdigest())

_task_texts={}
_tp=os.path.expanduser('~/zyrquen-platform/data/repo_tasks/tasks_v3.jsonl')
for _l in open(_tp):
    _r=json.loads(_l)
    _task_texts.setdefault((_r['repo'],_r['function']),[]).append(_r['task'])
rows.sort(key=lambda r:(r['repo'],r['function']) in _task_texts)
print('already',len(seen),flush=True)
tried=verified=0; buf=[]
for r in rows:
    if tried>=LIMIT: break
    base=os.path.join(BASE,r['repo']); path=os.path.join(base,r['file'])
    orig=open(path).read()
    if r['code'] not in orig: continue
    test=None
    for _t in r['test_files']:
        if orig_pass(base,_t):
            test=_t; break
    if test is None: continue
    for broken,kind in mutations(r['code']):
        if tried>=LIMIT: break
        key=hashlib.sha256((r['repo']+r['function']+broken).encode()).hexdigest()
        if key in seen: continue
        if any(broken in _tt for _tt in _task_texts.get((r['repo'],r['function']),[])): continue
        seen.add(key); tried+=1
        open(path,'w').write(orig.replace(r['code'],broken,1))
        try:
            p=subprocess.run([sys.executable,'-m','pytest',test,'-q','-x','-p','no:cacheprovider','--tb=no'],cwd=base,capture_output=True,text=True,timeout=120,env=ENV)
            fail=p.returncode!=0; msg=(p.stdout+p.stderr)[-800:]
        except subprocess.TimeoutExpired:
            fail=True; msg='TIMEOUT'
        finally:
            open(path,'w').write(orig)
        verified+=fail
        buf.append({**r,'broken_code':broken,'bug_family':kind,'test_file':test,'original_test_pass':True,'mutated_test_fail':fail,'failure_message':msg,'verified_pair':fail})
        print(tried,r['repo'],r['function'],kind,'VERIFIED' if fail else 'still_pass','total',verified,'rate',round(verified*100/tried),'%',flush=True)
        if tried%10==0:
            with open(outp,'a') as f:
                for x in buf: f.write(json.dumps(x)+'\n')
            buf=[]; print('checkpoint',tried,flush=True)
if buf:
    with open(outp,'a') as f:
        for x in buf: f.write(json.dumps(x)+'\n')
print('DONE tried',tried,'verified',verified)
