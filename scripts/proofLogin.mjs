import crypto from 'node:crypto';
import fs from 'node:fs';

export function loadEnv() {
  for (const line of fs.readFileSync('.env', 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$/);
    if (!m || process.env[m[1]]) continue;
    let v = m[2].trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
    process.env[m[1]] = v;
  }
}

export async function loginOwner() {
  loadEnv();
  const issuer = process.env.ZYRQUEN_AUTH_ISSUER || 'http://localhost:3100';
  const audience = process.env.ZYRQUEN_AUTH_AUDIENCE || 'https://api.zyrquen.local';
  const clientId = process.env.ZYRQUEN_AUTH_CLIENT_ID || 'zyrquen-web';
  const redirectUri = 'http://localhost:3000/auth/callback';
  const cookies = new Map();
  const req = async (url, opts = {}) => {
    const headers = { ...(opts.headers || {}) };
    if (cookies.size) headers.cookie = [...cookies].map(([k, v]) => `${k}=${v}`).join('; ');
    const res = await fetch(url, { ...opts, headers, redirect: 'manual' });
    for (const c of res.headers.getSetCookie?.() || []) {
      const [pair] = c.split(';'); const i = pair.indexOf('=');
      if (i > 0) cookies.set(pair.slice(0, i).trim(), pair.slice(i + 1).trim());
    }
    return res;
  };
  const parseForm = (html, base) => {
    const form = html.match(/<form[^>]*>/i)?.[0];
    if (!form) return null;
    const attr = (tag, name) => tag.match(new RegExp(`${name}="([^"]*)"`, 'i'))?.[1] || '';
    const body = new URLSearchParams();
    for (const tag of html.match(/<input[^>]*>/gi) || []) {
      const name = attr(tag, 'name'); if (!name) continue;
      if (['username', 'login', 'email'].includes(name)) body.set(name, 'owner');
      else if (attr(tag, 'type').toLowerCase() === 'password' || name === 'password') {
        body.set(name, process.env.ZYRQUEN_PROOF_PASSWORD || '');
      } else body.set(name, attr(tag, 'value'));
    }
    return { action: new URL(attr(form, 'action') || base, base).toString(), body };
  };
  const d = await (await fetch(`${issuer}/.well-known/openid-configuration`)).json();
  const verifier = crypto.randomBytes(32).toString('base64url');
  const auth = new URL(d.authorization_endpoint);
  auth.search = new URLSearchParams({
    client_id: clientId, response_type: 'code', scope: 'openid profile email',
    redirect_uri: redirectUri, resource: audience,
    code_challenge: crypto.createHash('sha256').update(verifier).digest('base64url'),
    code_challenge_method: 'S256',
    state: crypto.randomBytes(16).toString('hex'),
    nonce: crypto.randomBytes(16).toString('hex'),
  }).toString();
  let url = auth.toString(), opts = {}, callback = null;
  for (let i = 0; i < 15 && !callback; i++) {
    const res = await req(url, opts);
    const location = res.headers.get('location');
    if (res.status >= 300 && res.status < 400 && location) {
      const next = new URL(location, url).toString();
      if (next.startsWith(redirectUri)) callback = next; else { url = next; opts = {}; }
      continue;
    }
    const form = parseForm(await res.text(), url);
    if (!form) throw new Error(`LOGIN_FORM_NOT_FOUND_${res.status}`);
    url = form.action;
    opts = { method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' }, body: form.body };
  }
  if (!callback) throw new Error('LOGIN_CALLBACK_NOT_REACHED');
  const code = new URL(callback).searchParams.get('code');
  if (!code) throw new Error('LOGIN_CODE_MISSING');
  const tokenRes = await fetch(d.token_endpoint, {
    method: 'POST', headers: { 'content-type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'authorization_code', client_id: clientId, code,
      redirect_uri: redirectUri, code_verifier: verifier, resource: audience }),
  });
  const token = await tokenRes.json();
  if (!tokenRes.ok || !token.access_token) throw new Error('TOKEN_EXCHANGE_FAILED');
  return token.access_token;
}
