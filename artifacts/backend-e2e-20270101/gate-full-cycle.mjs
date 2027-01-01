import { createHash, randomBytes } from 'node:crypto';
const ISSUER = 'http://localhost:3100';
const AUDIENCE = 'https://api.zyrquen.local';
const REDIRECT = 'http://localhost:3000/auth/callback';
const password = process.env.ZYRQUEN_OWNER_PASSWORD || '';
if (!password) { console.error('no password in env'); process.exit(1); }
const cookies = new Map();
function storeCookies(res) {
  for (const c of res.headers.getSetCookie?.() || []) {
    const [pair] = c.split(';'); const i = pair.indexOf('=');
    if (i > 0) cookies.set(pair.slice(0, i).trim(), pair.slice(i + 1).trim());
  }
}
async function req(url, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (cookies.size) headers.cookie = [...cookies].map(([k, v]) => `${k}=${v}`).join('; ');
  const res = await fetch(url, { ...opts, headers, redirect: 'manual' });
  storeCookies(res);
  return res;
}
const b64url = (buf) => buf.toString('base64url');
const verifier = b64url(randomBytes(32));
const challenge = b64url(createHash('sha256').update(verifier).digest());
const state = b64url(randomBytes(16));
const nonce = b64url(randomBytes(16));
const authUrl = new URL(ISSUER + '/auth');
for (const [k, v] of Object.entries({
  response_type: 'code', client_id: 'zyrquen-web', redirect_uri: REDIRECT,
  scope: 'openid profile email', state, nonce,
  code_challenge: challenge, code_challenge_method: 'S256',
  audience: AUDIENCE, resource: AUDIENCE,
})) authUrl.searchParams.set(k, v);

let res = await req(authUrl);
let location = res.headers.get('location');
console.log('authorize ->', res.status, location);
if (!location?.includes('/interaction/')) { console.error('expected interaction redirect'); process.exit(1); }
res = await req(new URL(location, ISSUER));
console.log('interaction page ->', res.status);
const loginUrl = new URL(location, ISSUER).pathname + '/login';
res = await req(new URL(loginUrl, ISSUER), {
  method: 'POST',
  headers: { 'content-type': 'application/x-www-form-urlencoded' },
  body: new URLSearchParams({ username: 'owner', password }),
});
location = res.headers.get('location');
console.log('login submit ->', res.status, location);
let code = null;
for (let step = 0; step < 10 && location; step++) {
  const next = new URL(location, ISSUER);
  if (next.origin === 'http://localhost:3000' && next.pathname === '/auth/callback') {
    code = next.searchParams.get('code');
    console.log('callback state ok:', next.searchParams.get('state') === state, 'code present:', Boolean(code));
    break;
  }
  res = await req(next);
  location = res.headers.get('location');
  console.log('follow ->', res.status, location);
}
if (!code) { console.error('no authorization code'); process.exit(1); }
res = await fetch(ISSUER + '/token', {
  method: 'POST',
  headers: { 'content-type': 'application/x-www-form-urlencoded' },
  body: new URLSearchParams({
    grant_type: 'authorization_code', code, redirect_uri: REDIRECT,
    client_id: 'zyrquen-web', code_verifier: verifier, resource: AUDIENCE,
  }),
});
const token = await res.json();
console.log('token endpoint ->', res.status, 'token_type:', token.token_type, 'expires_in:', token.expires_in, 'scope:', token.scope);
if (!token.access_token || !token.id_token) { console.error('token response missing fields', Object.keys(token)); process.exit(1); }
const decode = (jwt) => JSON.parse(Buffer.from(jwt.split('.')[1], 'base64url').toString());
const at = decode(token.access_token);
const idt = decode(token.id_token);
console.log('access_token claims:', { iss: at.iss, aud: at.aud, sub: at.sub, roles: at.roles, scope: at.scope });
console.log('id_token claims:', { iss: idt.iss, aud: idt.aud, sub: idt.sub, nonceOk: idt.nonce === nonce });

const gApi='http://127.0.0.1:3000';
const gH={authorization:`Bearer ${token.access_token}`,'content-type':'application/json'};
async function gCall(m,p,b){const r=await fetch(gApi+p,{method:m,headers:gH,body:b===undefined?undefined:JSON.stringify(b)});const t=await r.text();let j;try{j=JSON.parse(t)}catch{j={raw:t.slice(0,300)}}return{s:r.status,j}}
const gPick=(j,ks)=>Object.fromEntries(ks.filter(k=>j&&j[k]!==undefined).map(k=>[k,j[k]]));
let gFail=0;const gCheck=(l,ok,x='')=>{console.log(ok?'PASS':'FAIL',l,x);if(!ok)gFail++};
const gProject='gate-proof-20270101';
const gS=await gCall('POST','/api/terminal/sessions',{workspaceProjectId:gProject});
console.log('session ->',gS.s,JSON.stringify(gPick(gS.j,['ok','id','state','code','approved','executionAllowed'])));
const gSid=gS.j.id;
gCheck('session created',gS.s===201&&/^[0-9a-f-]{36}$/i.test(gSid||''));
const gPayload=id=>({sessionId:gSid,executionId:id,workspaceProjectId:gProject,command:'echo gate-proof',cwd:'.'});
const gShow=(l,r)=>console.log(l,'->',r.s,JSON.stringify(gPick(r.j,['ok','state','preflight','code','approved','executionAllowed','approvalVerified','commandSha256','blockers'])).slice(0,700));
const gNeg=crypto.randomUUID();
gShow('preflight(no-approval)',await gCall('POST','/api/terminal/preflight',gPayload(gNeg)));
const gNo=await gCall('POST','/api/terminal/executions',gPayload(gNeg));
gShow('execute(no-approval)',gNo);
gCheck('execute without approval blocked',gNo.s===409&&gNo.j.approvalVerified===false,`HTTP ${gNo.s} approvalVerified=${gNo.j.approvalVerified}`);
const gExec=crypto.randomUUID();
const gPre=await gCall('POST','/api/terminal/preflight',gPayload(gExec));
gShow('preflight',gPre);
const gHash=gPre.j.commandSha256;
gCheck('preflight hash',gPre.s===200&&/^[a-f0-9]{64}$/i.test(gHash||''));
const gAp=await gCall('POST','/api/terminal/approvals',{sessionId:gSid,executionId:gExec,workspaceProjectId:gProject,commandSha256:gHash,decision:'APPROVED',reason:'ApprovalGate full-cycle proof'});
console.log('approval ->',gAp.s,JSON.stringify(gAp.j).slice(0,500));
gCheck('admin approval recorded',gAp.s===200||gAp.s===201,`HTTP ${gAp.s}`);
const gEx=await gCall('POST','/api/terminal/executions',gPayload(gExec));
gShow('execute(approved)',gEx);
gCheck('approved but execution disabled',gEx.s===409&&gEx.j.code==='EXECUTION_DISABLED'&&gEx.j.approvalVerified===true&&gEx.j.executionAllowed===false,`HTTP ${gEx.s} code=${gEx.j.code} approvalVerified=${gEx.j.approvalVerified}`);
const gRe=await gCall('POST','/api/terminal/executions',gPayload(gExec));
gShow('execute(repeat)',gRe);
console.log('REPEAT approvalVerified=',gRe.j.approvalVerified,'code=',gRe.j.code);
const gList=await gCall('GET',`/api/terminal/sessions/${gSid}/approvals`);
const gApps=gList.j.approvals||[];
console.log('approvals ->',gList.s,'count=',gApps.length,JSON.stringify(gApps.map(a=>({decision:a.decision,execution_id:a.execution_id,expires_at:a.expires_at,consumed_at:a.consumed_at}))).slice(0,500));
gCheck('approval listed',gApps.some(a=>a.decision==='APPROVED'));
const gAudit=await gCall('GET','/api/terminal/audit/verify');
console.log('audit verify ->',gAudit.s,JSON.stringify(gAudit.j).slice(0,500));
gCheck('audit chain valid',gAudit.s===200&&(gAudit.j.ok===true||gAudit.j.audit?.valid===true));
const gHist=await gCall('GET',`/api/terminal/history?sessionId=${gSid}`);
console.log('history ->',gHist.s,JSON.stringify(gHist.j).slice(0,500));
console.log(gFail===0?'GATE_FULL_CYCLE_PASS':'GATE_FULL_CYCLE_FAIL '+gFail);
process.exitCode=gFail?1:0;
