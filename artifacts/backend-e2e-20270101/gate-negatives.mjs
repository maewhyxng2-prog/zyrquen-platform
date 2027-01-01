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
const gProject='gate-neg-20270101';
const gS=await gCall('POST','/api/terminal/sessions',{workspaceProjectId:gProject});
const gSid=gS.j.id;
console.log('session ->',gS.s,gSid);
const gPayload=(id,over={})=>({sessionId:gSid,executionId:id,workspaceProjectId:gProject,command:'echo gate-proof',cwd:'.',...over});
const gShow=(l,r)=>console.log(l,'->',r.s,JSON.stringify(gPick(r.j,['ok','code','error','message','approved','executionAllowed','approvalVerified','commandSha256','blockers'])).slice(0,600));
const gExec=crypto.randomUUID();
const gPre=await gCall('POST','/api/terminal/preflight',gPayload(gExec));
const gHash=gPre.j.commandSha256;
const gAp=await gCall('POST','/api/terminal/approvals',{sessionId:gSid,executionId:gExec,workspaceProjectId:gProject,commandSha256:gHash,decision:'APPROVED',reason:'ApprovalGate negatives proof'});
console.log('approval ->',gAp.s,JSON.stringify(gAp.j).slice(0,300));
gCheck('approval recorded',gAp.s===201);
const gChanged=await gCall('POST','/api/terminal/executions',gPayload(gExec,{command:'echo changed'}));
gShow('execute(changed-command)',gChanged);
gCheck('changed command not verified',gChanged.j.approvalVerified===false,`HTTP ${gChanged.s} approvalVerified=${gChanged.j.approvalVerified}`);
const gWs=await gCall('POST','/api/terminal/executions',gPayload(gExec,{workspaceProjectId:'other-project'}));
gShow('execute(changed-workspace)',gWs);
gCheck('changed workspace not verified',gWs.j.approvalVerified!==true,`HTTP ${gWs.s} approvalVerified=${gWs.j.approvalVerified}`);
const gExec2=crypto.randomUUID();
const gPre2=await gCall('POST','/api/terminal/preflight',gPayload(gExec2));
const gCross=await gCall('POST','/api/terminal/approvals',{sessionId:gSid,executionId:gExec2,workspaceProjectId:'other-project',commandSha256:gPre2.j.commandSha256,decision:'APPROVED',reason:'cross workspace attempt'});
console.log('approval(cross-workspace) ->',gCross.s,JSON.stringify(gCross.j).slice(0,400));
gCheck('cross-workspace approval rejected',gCross.s>=400,`HTTP ${gCross.s}`);
const gUnknown=await gCall('POST','/api/terminal/approvals',{sessionId:crypto.randomUUID(),executionId:crypto.randomUUID(),workspaceProjectId:gProject,commandSha256:gHash,decision:'APPROVED',reason:'unknown session attempt'});
console.log('approval(unknown-session) ->',gUnknown.s,JSON.stringify(gUnknown.j).slice(0,400));
gCheck('unknown session approval rejected',gUnknown.s>=400,`HTTP ${gUnknown.s}`);
const gAudit=await gCall('GET','/api/terminal/audit/verify');
console.log('audit verify ->',gAudit.s,JSON.stringify(gAudit.j).slice(0,400));
gCheck('audit chain still valid',gAudit.s===200&&gAudit.j.audit?.valid===true);
console.log(gFail===0?'GATE_NEGATIVES_PASS':'GATE_NEGATIVES_FAIL '+gFail);
process.exitCode=gFail?1:0;
