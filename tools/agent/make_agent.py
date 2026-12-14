"""
Creates or updates grandma's ElevenLabs agent.

    python tools/agent/make_agent.py [--secrets V:/PICO/secrets/keys.env] [--brain muse|gemini-3.5-flash]

- Reads ELEVENLABS_API_KEY, RELAY_KEY and RELAY_URL from the secrets file (never printed).
- Her brain is Meta's Muse through our relay (relay/), with ElevenLabs-hosted backups if Muse fails.
- Her personality comes from tools/agent/grandma_prompt.md; the memories are dynamic variables that the
  app fills from app/src/main/assets/family/grandma.json at the start of each conversation. The
  placeholders set here (the same file) are only for tests in the dashboard and talk_test.mjs.
- The agent id is written to relay/wrangler.toml (AGENT_ID) and the secrets file; redeploy the relay after
  the first run.
"""
import argparse, json, os, re, sys, urllib.request, urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
API = "https://api.elevenlabs.io"
NAME = "Grandma Rose (Living Room of Memories)"
VOICE = "5u41aNhyCU6hXOcjPPv0"  # "Carol" from the voice library: warm, conversational older woman
MUSE_MODEL = "muse-ember-1.1"
BACKUPS = ["gemini-3.5-flash", "claude-haiku-5-5"]
PLACES = ["window", "dining_table", "kitchen_island", "sink", "sofa", "user"]
LOOK_TARGETS = ["user", "window", "dining_table", "kitchen_island", "sink"]


def secrets(path):
    out = {}
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def call(method, path, key, body=None):
    req = urllib.request.Request(API + path, method=method, headers={"xi-api-key": key, "Content-Type": "application/json"},
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            text = r.read().decode()
            return r.status, (json.loads(text) if text else {})
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:2000]


def family_vars(family):
    """Same text the app builds (GrandmaAgent.kt): keep the two in step."""
    return {
        "name": family["name"],
        "about": family["about"],
        "style": "\n".join("- " + s for s in family["style"]),
        "memories": "\n".join(f"- {m['title']}: {m['text']}" for m in family["memories"]),
        "room_state": "You are sitting on the sofa. The person is sitting in the armchair across from you.",
    }


def client_tool(name, description, props=None, required=None):
    params = {"type": "object", "properties": props or {}, "required": required or []}
    return {
        "type": "client", "name": name, "description": description, "parameters": params,
        # She says a few words first, the app answers at once, then she carries on talking.
        "expects_response": True, "execution_mode": "immediate", "pre_tool_speech": "force",
        "response_timeout_secs": 5,
    }


def tools():
    return [
        client_tool("walk_to", "Walk to a place in the living room. 'user' walks over to stand near the person.",
                    {"place": {"type": "string", "enum": PLACES, "description": "Where to walk."}}, ["place"]),
        client_tool("sit_down", "Go back to the sofa (if not there) and sit down."),
        client_tool("stand_up", "Stand up from the sofa."),
        client_tool("look_at", "Turn to look at the person or at a place in the room.",
                    {"target": {"type": "string", "enum": LOOK_TARGETS, "description": "What to look at."}}, ["target"]),
    ]


def ensure_secret(key, relay_key):
    status, body = call("GET", "/v1/convai/secrets?search=grandma-relay-key", key)
    if status == 200:
        for s in body.get("secrets", []):
            if s.get("name") == "grandma-relay-key":
                return s["secret_id"]
    status, body = call("POST", "/v1/convai/secrets", key, {"type": "new", "name": "grandma-relay-key", "value": relay_key})
    if status != 200:
        sys.exit(f"could not store the relay key in ElevenLabs: {status} {body}")
    return body["secret_id"]


def ensure_voice(key):
    status, _ = call("GET", f"/v1/voices/{VOICE}", key)
    if status == 200:
        return
    status, body = call("GET", f"/v1/shared-voices?search=Carol&page_size=50", key)
    owner = next((v["public_owner_id"] for v in (body.get("voices", []) if status == 200 else []) if v["voice_id"] == VOICE), None)
    if not owner:
        sys.exit("voice not found in the library")
    status, body = call("POST", f"/v1/voices/add/{owner}/{VOICE}", key, {"new_name": "Grandma Rose (Carol)"})
    print("added library voice:", status)


def brain(choice, secret_id, relay_url):
    """'muse': Meta's Muse through the relay, with ElevenLabs-hosted backups. Anything else: that hosted model."""
    if choice != "muse":
        return {"llm": choice, "backup_llm_config": {"preference": "override", "order": [b for b in BACKUPS if b != choice]}}
    return {
        "llm": "custom-llm",
        "custom_llm": {"url": relay_url.rstrip("/") + "/v1", "model_id": MUSE_MODEL,
                       "api_key": {"secret_id": secret_id}, "api_type": "chat_completions"},
        "backup_llm_config": {"preference": "override", "order": BACKUPS},
        "cascade_timeout_seconds": 3,
    }


def config(secret_id, relay_url, family, choice):
    prompt = open(os.path.join(ROOT, "tools", "agent", "grandma_prompt.md"), encoding="utf-8").read()
    return {
        "name": NAME,
        "conversation_config": {
            # gentle with silence: one nudge after 20 s, hang up after 2 quiet minutes (credits)
            # if her brain is slow (Muse can take 2-4 s), a soft "Mm." covers the wait, only on slow turns
            "turn": {"turn_timeout": 20, "silence_end_call_timeout": 120,
                     "soft_timeout_config": {"timeout_seconds": 2.2, "message": "Mm.",
                                             "additional_soft_timeout_messages": ["Well now."],
                                             "max_soft_timeouts_per_generation": 1, "pause_after_filler": True,
                                             "disable_until_first_user_message": True}},
            "agent": {
                "first_message": "There you are, sweet pea. Come, tell me what's on your mind.",
                "language": "en",
                "dynamic_variables": {"dynamic_variable_placeholders": family_vars(family)},
                "prompt": {
                    "prompt": prompt,
                    **brain(choice, secret_id, relay_url),
                    "temperature": 0.7,
                    "max_tokens": 300,
                    "tools": tools(),
                },
            },
            "tts": {"voice_id": VOICE, "stability": 0.5, "similarity_boost": 0.8, "speed": 0.95},
            "conversation": {"max_duration_seconds": 900,
                             "client_events": ["conversation_initiation_metadata", "ping", "audio", "agent_response",
                                               "user_transcript", "interruption", "agent_response_correction",
                                               "client_tool_call", "agent_tool_response"]},
        },
        "platform_settings": {
            "auth": {"enable_auth": True},
            "privacy": {"record_voice": False, "retention_days": 7},
            # a spend guard: the app key ships inside the APK, so cap what anyone can run up
            "call_limits": {"agent_concurrency_limit": 3, "daily_limit": 60, "bursting_enabled": False},
        },
    }


def set_agent_id(agent_id, secrets_path):
    toml = os.path.join(ROOT, "relay", "wrangler.toml")
    text = open(toml, encoding="utf-8").read()
    open(toml, "w", encoding="utf-8").write(re.sub(r'AGENT_ID = "[^"]*"', f'AGENT_ID = "{agent_id}"', text))
    lines = [l for l in open(secrets_path, encoding="utf-8").read().splitlines() if not l.startswith("AGENT_ID=")]
    open(secrets_path, "w", encoding="utf-8").write("\n".join(lines + [f"AGENT_ID={agent_id}"]) + "\n")


def find_agent(key, known):
    """The agent named in the secrets file if it still exists, else the newest one with our name."""
    if known and call("GET", f"/v1/convai/agents/{known}", key)[0] == 200:
        return known
    status, body = call("GET", "/v1/convai/agents?page_size=100", key)
    if status == 200:
        for a in body.get("agents", []):
            if a.get("name") == NAME:
                return a["agent_id"]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--secrets", default="V:/PICO/secrets/keys.env")
    ap.add_argument("--brain", default="muse", help="'muse' (default) or an ElevenLabs-hosted model such as gemini-3.5-flash")
    a = ap.parse_args()
    s = secrets(a.secrets)
    key = s["ELEVENLABS_API_KEY"]
    family = json.load(open(os.path.join(ROOT, "app", "src", "main", "assets", "family", "grandma.json"), encoding="utf-8"))

    ensure_voice(key)
    cfg = config(ensure_secret(key, s["RELAY_KEY"]), s["RELAY_URL"], family, a.brain)
    agent_id = find_agent(key, s.get("AGENT_ID"))
    if agent_id:
        status, body = call("PATCH", f"/v1/convai/agents/{agent_id}", key, cfg)
        print("updated agent:", status, "" if status == 200 else body)
    else:
        status, body = call("POST", "/v1/convai/agents/create", key, cfg)
        if status != 200:
            sys.exit(f"create failed: {status} {body}")
        agent_id = body["agent_id"]
        print("created agent", agent_id)
    set_agent_id(agent_id, a.secrets)

    print("brain:", a.brain, "- test with: node tools/agent/talk_test.mjs")


if __name__ == "__main__":
    main()
