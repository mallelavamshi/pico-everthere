/**
 * Grandma's relay (Cloudflare Worker). It holds the API keys so the app never does.
 *
 *  POST /v1/chat/completions  The ElevenLabs agent's "custom LLM". Forwards to Meta's Muse
 *                             (OpenAI-compatible), sets fast reasoning, streams the answer back.
 *                             Auth: Bearer RELAY_KEY (stored as a secret in the ElevenLabs agent).
 *  GET  /eleven/token         A short-lived conversation token for the app to start a voice session
 *                             with the agent, so the ElevenLabs key stays here. Auth: X-App-Key.
 *  GET  /probe                Checks Muse from Cloudflare's network and times it. Auth: X-App-Key.
 *
 * Secrets (wrangler secret put): META_API_KEY, ELEVENLABS_API_KEY, RELAY_KEY, APP_KEY.
 * Vars (wrangler.toml): META_BASE, META_MODEL, REASONING, AGENT_ID.
 * Stateless: nothing is stored; memories travel in the conversation and are not kept.
 */
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    try {
      if (url.pathname === "/health") return json({ ok: true });
      if (url.pathname === "/v1/chat/completions" && req.method === "POST") return await chat(req, env);
      if (url.pathname === "/eleven/token" && req.method === "GET") return await token(req, env);
      if (url.pathname === "/probe" && req.method === "GET") return await probe(req, env, url);
      return json({ error: "not found" }, 404);
    } catch (e) {
      console.log("relay error", e && e.stack || String(e));
      return json({ error: "relay error" }, 500);
    }
  },
};

/** Fields the Muse chat API accepts; anything else the agent sends is dropped. */
const PASS = ["messages", "tools", "temperature", "top_p", "max_tokens", "max_completion_tokens", "stop", "parallel_tool_calls"];

/**
 * When Muse fails, answer "unavailable" at once for a while so the agent's backup model takes over
 * without waiting on Meta every turn. Per isolate, which is good enough.
 */
let museDownUntil = 0;
const MUSE_RETRY_MS = 60_000;

async function chat(req, env) {
  if (bearer(req) !== env.RELAY_KEY) return json({ error: "unauthorized" }, 401);
  if (Date.now() < museDownUntil) {
    console.log(JSON.stringify({ at: "chat", skipped: "muse marked down" }));
    return json({ error: { message: "muse unavailable" } }, 503);
  }
  const body = await req.json();
  const out = { model: env.META_MODEL, stream: true, reasoning_effort: env.REASONING };
  for (const k of PASS) if (body[k] !== undefined) out[k] = body[k];
  if (out.tools && out.tools.length) out.tool_choice = "auto"; // the only choice Muse accepts
  else delete out.tools;
  const t0 = Date.now();
  const r = await fetch(`${env.META_BASE}/chat/completions`, {
    method: "POST",
    headers: { "Authorization": `Bearer ${env.META_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify(out),
  });
  console.log(JSON.stringify({ at: "chat", model: out.model, status: r.status, headersMs: Date.now() - t0,
    messages: (out.messages || []).length, tools: (out.tools || []).length }));
  if (!r.ok) {
    const text = await r.text();
    console.log("muse error", r.status, text.slice(0, 400));
    if (r.status >= 500 || r.status === 429) museDownUntil = Date.now() + MUSE_RETRY_MS;
    return json({ error: { message: `muse ${r.status}`, detail: text.slice(0, 400) } }, 502);
  }
  return new Response(r.body, {
    status: 200,
    headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", "Connection": "keep-alive" },
  });
}

async function token(req, env) {
  if (req.headers.get("X-App-Key") !== env.APP_KEY) return json({ error: "unauthorized" }, 401);
  if (!env.AGENT_ID) return json({ error: "no agent yet" }, 503);
  const r = await fetch(`https://api.elevenlabs.io/v1/convai/conversation/token?agent_id=${encodeURIComponent(env.AGENT_ID)}`,
    { headers: { "xi-api-key": env.ELEVENLABS_API_KEY } });
  const text = await r.text();
  if (!r.ok) { console.log("token error", r.status, text.slice(0, 300)); return json({ error: `elevenlabs ${r.status}` }, 502); }
  const d = JSON.parse(text);
  return json({ token: d.token, agentId: env.AGENT_ID });
}

async function probe(req, env, url) {
  if (req.headers.get("X-App-Key") !== env.APP_KEY) return json({ error: "unauthorized" }, 401);
  const model = url.searchParams.get("model") || env.META_MODEL;
  const effort = url.searchParams.get("effort") || env.REASONING;
  const t0 = Date.now();
  const r = await fetch(`${env.META_BASE}/chat/completions`, {
    method: "POST",
    headers: { "Authorization": `Bearer ${env.META_API_KEY}`, "Content-Type": "application/json" },
    body: JSON.stringify({
      model, reasoning_effort: effort, stream: true, max_tokens: 60,
      messages: [
        { role: "system", content: "You are a warm grandmother. Answer in one short sentence." },
        { role: "user", content: "Hi Grandma, what did you have for breakfast?" },
      ],
    }),
  });
  const headersMs = Date.now() - t0;
  if (!r.ok) return json({ model, effort, status: r.status, headersMs, body: (await r.text()).slice(0, 300) });
  // time to the first piece of answer text, and the whole answer
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "", text = "", firstTextMs = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim(); buf = buf.slice(i + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      try {
        const delta = JSON.parse(data).choices?.[0]?.delta?.content;
        if (delta) { if (firstTextMs === null) firstTextMs = Date.now() - t0; text += delta; }
      } catch (_) {}
    }
  }
  return json({ model, effort, status: r.status, headersMs, firstTextMs, totalMs: Date.now() - t0, text });
}

function bearer(req) {
  const h = req.headers.get("Authorization") || "";
  return h.startsWith("Bearer ") ? h.slice(7) : null;
}

function json(o, status = 200) {
  return new Response(JSON.stringify(o), { status, headers: { "Content-Type": "application/json" } });
}
