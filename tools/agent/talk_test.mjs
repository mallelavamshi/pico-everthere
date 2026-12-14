// Talks to grandma's agent by text over its WebSocket and prints what she says and does.
//   node tools/agent/talk_test.mjs [secrets.env] [--dump file.jsonl] ["message" ...]
// --dump writes each audio chunk (16 kHz PCM, base64) with its character timings, for tuning the lip-sync.
// Uses the same dynamic variables the app sends. Needs Node 22+ (built-in WebSocket).
import { readFileSync, appendFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const args = process.argv.slice(2);
const secretsPath = args[0] && args[0].endsWith(".env") ? args.shift() : "V:/PICO/secrets/keys.env";
const dump = args[0] === "--dump" ? (args.shift(), args.shift()) : null;
if (dump) writeFileSync(dump, "");
const env = Object.fromEntries(readFileSync(secretsPath, "utf8").split(/\r?\n/).filter(l => l.includes("="))
  .map(l => [l.slice(0, l.indexOf("=")).trim(), l.slice(l.indexOf("=") + 1).trim()]));
const family = JSON.parse(readFileSync(join(root, "app/src/main/assets/family/grandma.json"), "utf8"));
const vars = {
  name: family.name,
  about: family.about,
  style: family.style.map(s => "- " + s).join("\n"),
  memories: family.memories.map(m => `- ${m.title}: ${m.text}`).join("\n"),
  room_state: "You are sitting on the sofa. The person is sitting in the armchair across from you.",
};
const messages = args.length ? args : [
  "Hi Grandma!",
  "Can you come over here and stand with me for a bit?",
  "Tell me about the day at the beach.",
  "What was the name of my first dog?",
  "Are you really her?",
  "Okay, you can go sit back down now.",
];

const signed = await fetch(`https://api.elevenlabs.io/v1/convai/conversation/get-signed-url?agent_id=${env.AGENT_ID}`,
  { headers: { "xi-api-key": env.ELEVENLABS_API_KEY } }).then(r => r.json());
if (!signed.signed_url) { console.error("no signed url", signed); process.exit(1); }

const ws = new WebSocket(signed.signed_url);
let sentAt = 0, firstText = 0, firstAudio = 0, audioBytes = 0, aligned = 0, turn = -1, idleTimer = null;
const t = () => ((Date.now() - sentAt) / 1000).toFixed(2) + "s";

function next() {
  turn++;
  if (turn >= messages.length) { setTimeout(() => ws.close(), 500); return; }
  console.log(`\n  you: ${messages[turn]}`);
  sentAt = Date.now(); firstText = 0; firstAudio = 0;
  ws.send(JSON.stringify({ type: "user_message", text: messages[turn] }));
}
function quietThen(fn, ms = 6000) { clearTimeout(idleTimer); idleTimer = setTimeout(fn, ms); }

ws.onopen = () => {
  ws.send(JSON.stringify({ type: "conversation_initiation_client_data", dynamic_variables: vars }));
  sentAt = Date.now();
};
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  switch (m.type) {
    case "conversation_initiation_metadata":
      console.log("connected:", m.conversation_initiation_metadata_event?.conversation_id,
        "out:", m.conversation_initiation_metadata_event?.agent_output_audio_format); break;
    case "ping": ws.send(JSON.stringify({ type: "pong", event_id: m.ping_event.event_id })); break;
    case "agent_response":
      if (!firstText) firstText = Date.now();
      console.log(`  her [text ${t()}]: ${m.agent_response_event.agent_response}`);
      quietThen(next); break;
    case "audio": {
      if (!firstAudio) { firstAudio = Date.now(); console.log(`       [first audio ${t()}]`); }
      audioBytes += (m.audio_event.audio_base_64 || "").length * 0.75;
      if (m.audio_event.alignment) aligned++;
      if (dump) appendFileSync(dump, JSON.stringify({ id: m.audio_event.event_id, audio: m.audio_event.audio_base_64, alignment: m.audio_event.alignment }) + "\n");
      quietThen(next); break;
    }
    case "client_tool_call":
      console.log(`  her [action ${t()}]: ${m.client_tool_call.tool_name}(${JSON.stringify(m.client_tool_call.parameters)})`);
      ws.send(JSON.stringify({ type: "client_tool_result", tool_call_id: m.client_tool_call.tool_call_id, result: "done", is_error: false }));
      quietThen(next); break;
    case "agent_response_correction": console.log("  (cut short)"); break;
    case "interruption": break;
    case "agent_tool_response": break;
    default: if (!["user_transcript"].includes(m.type)) console.log("  event:", m.type);
  }
};
ws.onerror = (e) => console.error("ws error", e.message || e);
ws.onclose = (e) => {
  console.log(`\nclosed (${e.code} ${e.reason || ""}). audio ${(audioBytes / 1024).toFixed(0)} KB, chunks with alignment: ${aligned}`);
  process.exit(0);
};
