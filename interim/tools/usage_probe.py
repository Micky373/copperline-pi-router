#!/usr/bin/env python3
"""Probe how two free providers report cached tokens.

Sends the same long prompt twice to each provider and prints ONLY the usage
object of each reply, plus the field that holds cached tokens. Keys are read
from a .env file and are never printed.

Setup (.env, next to where you run this, and listed in .gitignore):
    GEMINI_API_KEY=...
    GROQ_API_KEY=...
    # optional model overrides:
    GEMINI_MODEL=gemini-3.5-flash-lite
    GROQ_MODEL=moonshotai/kimi-k2-instruct-0905

Run:  python3 interim/tools/usage_probe.py
Standard library only. Raw output is saved to usage_probe_output.json.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

PAUSE_S = 5  # gap between the two calls


def load_env(path=".env"):
    """Read KEY=VALUE lines into os.environ (does not override real env vars)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def long_prompt():
    """A stable prefix of roughly 3,000 tokens, so caching can apply."""
    para = ("The Copperline routing plugin reads a policy document, applies path "
            "floors after the engine answers, prices every model switch against "
            "the warm cache, and writes one trace record per decision. ")
    return (para * 60) + "\n\nQuestion: reply with the single word OK."


def post(url, headers, body):
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "usage-probe/1.0", **headers})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_body": e.read().decode()[:300]}
    except Exception as e:  # network problems etc.
        return {"_error": str(e)}


def gemini(prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 20}}
    r = post(url, {"x-goog-api-key": key}, body)
    return r.get("usageMetadata", r), "cachedContentTokenCount"


def groq(prompt):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        return None
    model = os.environ.get("GROQ_MODEL", "moonshotai/kimi-k2-instruct-0905")
    body = {"model": model, "max_tokens": 20,
            "messages": [{"role": "user", "content": prompt}]}
    r = post("https://api.groq.com/openai/v1/chat/completions",
             {"Authorization": f"Bearer {key}"}, body)
    return r.get("usage", r), "prompt_tokens_details.cached_tokens"


def main():
    load_env()
    prompt = long_prompt()
    out = {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "providers": {}}
    for name, fn in (("gemini", gemini), ("groq", groq)):
        if not os.environ.get(f"{name.upper()}_API_KEY"):
            print(f"[{name}] no key in .env, skipped")
            continue
        calls = []
        for i in (1, 2):
            usage, cached_field = fn(prompt)
            calls.append(usage)
            print(f"\n[{name}] call {i} usage:")
            print(json.dumps(usage, indent=1))
            if i == 1:
                time.sleep(PAUSE_S)
        out["providers"][name] = {"cached_field_to_look_at": cached_field, "calls": calls}
    Path("usage_probe_output.json").write_text(json.dumps(out, indent=1))
    print("\nSaved usage_probe_output.json (contains token counts only, no keys).")


if __name__ == "__main__":
    sys.exit(main())
