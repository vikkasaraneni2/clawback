// Issues the short-lived token the page sends with every model call (see _auth.js).
// POST only: browsers send the Origin header on a same-origin POST, so other sites cannot mint tokens.
import { client, issue, limiter, sameOrigin, TOKEN_TTL_MS } from './_auth.js';

const perClient = limiter(10, 60 * 1000);

export async function POST(request) {
 const headers = { 'Cache-Control': 'no-store' };
 if (!sameOrigin(request)) return new Response(null, { status: 403, headers });
 if (!process.env.OPENAI_API_KEY) return Response.json({ error: 'Model unavailable' }, { status: 503, headers });
 if (!perClient(client(request))) return new Response(null, { status: 429, headers });
 return Response.json({ token: await issue(request), expires_in: TOKEN_TTL_MS / 1000 }, { headers });
}
