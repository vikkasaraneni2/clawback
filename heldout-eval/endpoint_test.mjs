// Endpoint access checks: run from the repository root with `node heldout-eval/endpoint_test.mjs`.
// The model is stubbed, so this tests who is let through, not what the model answers.
import assert from 'node:assert/strict';

process.env.OPENAI_API_KEY = 'test-key';
process.env.CLAWBACK_SESSION_SECRET = 'test-secret';
const realFetch = globalThis.fetch;
globalThis.fetch = async (url, options) => {
 // Answer with the first tool the endpoint offered, so both endpoints accept the reply.
 if (String(url).includes('/chat/completions'))
  return Response.json({ choices: [{ message: { tool_calls: [{ function: { name: JSON.parse(options.body).tools[0].function.name, arguments: JSON.stringify({ kind: 'other', patient: null, member_id: null, claim_number: null, account_number: null, provider: null, statement_date: null, claim_status: 'unknown', network: 'unknown', amounts: [], rows: [] }) } }] } }] });
 return realFetch(url);
};
const { POST: session } = await import('../api/session.js');
const { POST: step } = await import('../api/step.js');
const { POST: read } = await import('../api/read.js');
const { TOKEN_TTL_MS } = await import('../api/_auth.js');

const SITE = 'https://clawback-bill-review.vercel.app';
const req = (path, { origin = SITE, token, ip = '1.2.3.4', body } = {}) => {
 const headers = { 'Content-Type': 'application/json', 'X-Forwarded-For': ip };
 if (origin) headers.Origin = origin;
 if (token) headers['X-Clawback-Token'] = token;
 return new Request(SITE + path, { method: 'POST', headers, body });
};
const STEP = JSON.stringify({ phase: 'start', status: 'unknown', questions: [] });
const READ = JSON.stringify({ lines: ['Patient: Test'] });
const newToken = async (ip) => (await (await session(req('/api/session', { ip }))).json()).token;
let n = 0;
const check = async (name, response, status) => { assert.equal((await response).status, status, name); n++; };

// Session issuing
await check('session: no Origin', session(req('/api/session', { origin: null })), 403);
await check('session: other site', session(req('/api/session', { origin: 'https://evil.example' })), 403);
const token = await newToken('1.2.3.4');
assert.ok(token && token.includes('.')); n++;

for (const [name, call, body] of [['step', step, STEP], ['read', read, READ]]) {
 await check(`${name}: no Origin (curl)`, call(req('/api/' + name, { origin: null, token, body })), 403);
 await check(`${name}: forged Origin, no token`, call(req('/api/' + name, { body })), 403);
 await check(`${name}: other site with token`, call(req('/api/' + name, { origin: 'https://evil.example', token, body })), 403);
 await check(`${name}: tampered token`, call(req('/api/' + name, { token: token.slice(0, -2) + 'xx', body })), 403);
 await check(`${name}: token used from another address`, call(req('/api/' + name, { token, ip: '9.9.9.9', body })), 403);
 await check(`${name}: valid token`, call(req('/api/' + name, { token, body })), 200);
}

// Expired token
const realNow = Date.now;
Date.now = () => realNow() + TOKEN_TTL_MS + 1000;
await check('step: expired token', step(req('/api/step', { token, body: STEP })), 403);
Date.now = realNow;

// Per-token budget: read allows 12 per token (1 used above), so calls 12+ are refused.
const t2 = await newToken('5.5.5.5');
const codes = [];
for (let i = 0; i < 14; i++) codes.push((await read(req('/api/read', { token: t2, ip: '5.5.5.5', body: READ }))).status);
assert.ok(codes.slice(0, 10).every((c) => c === 200) && codes.at(-1) === 429, 'read: per-token budget ' + codes); n++;

// Token issuing is limited per address (10 a minute).
const issued = [];
for (let i = 0; i < 12; i++) issued.push((await session(req('/api/session', { ip: '7.7.7.7' }))).status);
assert.ok(issued.slice(0, 10).every((c) => c === 200) && issued.at(-1) === 429, 'session: per-address limit ' + issued); n++;

console.log(`${n} endpoint checks passed`);
