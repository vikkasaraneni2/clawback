// Request checks shared by the model endpoints. Files starting with "_" are not routes on Vercel.
//
// The page asks /api/session for a short-lived signed token and sends it with every model call.
// A call without a valid token is refused before the model is reached, so the endpoints cannot be
// used as a free model service by a script that never loaded the page. Each token is tied to the
// client's address and has its own call budget; issuing tokens is rate limited per address.
//
// Limits are kept in this function instance's memory. They reset on a cold start and are not shared
// between instances; a shared store (Vercel KV / Upstash) is needed to make them exact.
import { timingSafeEqual } from 'node:crypto';

const enc = new TextEncoder();
export const TOKEN_TTL_MS = 10 * 60 * 1000;
const b64 = (bytes) => Buffer.from(bytes).toString('base64url');

function secret() {
 return process.env.CLAWBACK_SESSION_SECRET || process.env.OPENAI_API_KEY || '';
}

async function sign(data) {
 const key = await crypto.subtle.importKey('raw', enc.encode(secret()), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
 return b64(new Uint8Array(await crypto.subtle.sign('HMAC', key, enc.encode(data))));
}

export function client(request) {
 return (request.headers.get('X-Forwarded-For') || 'anon').split(',')[0].trim();
}

export function sameOrigin(request) {
 const origin = request.headers.get('Origin');
 return Boolean(origin) && origin === new URL(request.url).origin;
}

export async function issue(request, now = Date.now()) {
 const payload = { exp: now + TOKEN_TTL_MS, ip: await sign('ip:' + client(request)), n: b64(crypto.getRandomValues(new Uint8Array(12))) };
 const body = b64(enc.encode(JSON.stringify(payload)));
 return body + '.' + (await sign(body));
}

// The token's id if it is genuine, unexpired and issued to this client; otherwise null.
export async function verify(request, now = Date.now()) {
 const token = request.headers.get('X-Clawback-Token');
 if (!secret() || typeof token !== 'string' || token.length > 400) return null;
 const [body, sig] = token.split('.');
 if (!body || !sig) return null;
 const want = Buffer.from(await sign(body)), got = Buffer.from(sig);
 if (want.length !== got.length || !timingSafeEqual(want, got)) return null;
 let payload;
 try { payload = JSON.parse(Buffer.from(body, 'base64url').toString()); } catch { return null; }
 if (typeof payload?.exp !== 'number' || payload.exp < now || payload.exp > now + TOKEN_TTL_MS) return null;
 if (payload.ip !== (await sign('ip:' + client(request)))) return null;
 return typeof payload.n === 'string' ? payload.n : null;
}

// At most `max` uses per key in each window. Memory is bounded: old keys are dropped when it fills.
export function limiter(max, windowMs) {
 const seen = new Map();
 return (key, now = Date.now()) => {
  const window = Math.floor(now / windowMs);
  if (seen.size > 5000) seen.clear();
  const c = seen.get(key);
  if (!c || c.window !== window) { seen.set(key, { window, count: 1 }); return true; }
  return ++c.count <= max;
 };
}
