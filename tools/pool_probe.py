#!/usr/bin/env python3
"""Pool probe: can each candidate model take a Pi-sized first request?

Sends ONE request of roughly 33K tokens, with one tool definition, to each
candidate model and reports: HTTP status, seconds, tokens the provider
reported (prompt / completion / cached), and whether a tool call came back.

Keys are read from a .env file and are never printed. Standard library only.

Run:  python3 pool_probe.py [path/to/.env]
Output: a table on screen, and pool_probe_results.json next to this script.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_ENV = Path.home() / "Desktop/trp_2/week_1_new/pi_router/.env"
OUT = Path(__file__).with_name("pool_probe_results.json")

GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
NIM_MODELS = [
    "nvidia/nemotron-3.5-lightning-30b-a3b",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "moonshotai/kimi-k3.1-pro",
    "mistralai/mistral-large-4-1t-a52b",
    "z-ai/glm-5.3-flash",
    "minimaxai/minimax-m3.1-flash",
]
PAUSE_S = 4          # gap between calls, well under every RPM limit we know
TARGET_LINES = 1300  # about 33K tokens at roughly 25 tokens per line
TOOL_NAME = "read_file"
INSTRUCTION = ("\n\nTask: the file list above is long. Do not summarise it. "
               f"Call the {TOOL_NAME} tool with path 'README.md' and nothing else.")


def load_env(path):
    p = Path(path)
    if not p.exists():
        sys.exit(f"No .env at {p}")
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def big_prompt():
    """Unique numbered lines, so the size is real and not repetition."""
    lines = [f"File {i:04d}: src/module_{i % 97}/handler_{i}.py defines "
             f"function process_{i}(request, context) and returns status {i % 5}."
             for i in range(TARGET_LINES)]
    return "\n".join(lines) + INSTRUCTION


def post(url, headers, body):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "pool-probe/1.0", **headers})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.load(r), time.time() - t0
    except urllib.error.HTTPError as e:
        return e.code, {"_body": e.read().decode(errors="replace")[:200]}, time.time() - t0
    except Exception as e:  # network trouble, timeouts
        return 0, {"_error": str(e)[:200]}, time.time() - t0


def probe_gemini(model, prompt):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "tools": [{"functionDeclarations": [{
            "name": TOOL_NAME, "description": "Read a file from the repository.",
            "parameters": {"type": "object",
                           "properties": {"path": {"type": "string"}},
                           "required": ["path"]}}]}],
        "generationConfig": {"maxOutputTokens": 512},
    }
    status, data, secs = post(url, {"x-goog-api-key": key}, body)
    usage = data.get("usageMetadata", {})
    parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
    return {
        "status": status, "seconds": round(secs, 1),
        "prompt_tokens": usage.get("promptTokenCount"),
        "completion_tokens": usage.get("candidatesTokenCount"),
        "cached_tokens": usage.get("cachedContentTokenCount", 0),
        "tool_call": any("functionCall" in p for p in parts),
        "error": data.get("_body") or data.get("_error"),
    }


def probe_nim(model, prompt):
    key = os.environ.get("NVIDIA_API_KEY")
    if not key:
        return None
    body = {
        "model": model, "max_tokens": 512, "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
        "tools": [{"type": "function", "function": {
            "name": TOOL_NAME, "description": "Read a file from the repository.",
            "parameters": {"type": "object",
                           "properties": {"path": {"type": "string"}},
                           "required": ["path"]}}}],
    }
    status, data, secs = post("https://integrate.api.nvidia.com/v1/chat/completions",
                              {"Authorization": f"Bearer {key}"}, body)
    usage = data.get("usage", {})
    msg = (data.get("choices") or [{}])[0].get("message", {})
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
    return {
        "status": status, "seconds": round(secs, 1),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "cached_tokens": cached,
        "tool_call": bool(msg.get("tool_calls")),
        "error": data.get("_body") or data.get("_error"),
    }


def main():
    load_env(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_ENV)
    prompt = big_prompt()
    print(f"Prompt: {len(prompt):,} characters (about 33K tokens expected)\n")
    jobs = ([("gemini", m, probe_gemini) for m in GEMINI_MODELS] +
            [("nvidia-nim", m, probe_nim) for m in NIM_MODELS])
    results = []
    header = f"{'provider':<11}{'model':<40}{'http':>5}{'sec':>7}{'prompt':>8}{'out':>6}{'cached':>7}  tool"
    print(header)
    print("-" * len(header))
    for provider, model, fn in jobs:
        r = fn(model, prompt)
        if r is None:
            print(f"{provider:<11}{model:<40} skipped (no key in .env)")
            continue
        r.update(provider=provider, model=model)
        results.append(r)
        print(f"{provider:<11}{model:<40}{r['status']:>5}{r['seconds']:>7}"
              f"{str(r['prompt_tokens']):>8}{str(r['completion_tokens']):>6}"
              f"{str(r['cached_tokens']):>7}  {'yes' if r['tool_call'] else 'no'}")
        if r["error"]:
            print(f"    error: {r['error']}")
        time.sleep(PAUSE_S)
    OUT.write_text(json.dumps(
        {"run_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "results": results}, indent=1))
    print(f"\nSaved {OUT} (token counts and statuses only, no keys).")


if __name__ == "__main__":
    main()
