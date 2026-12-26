"""Ask a running on-device model a few things, exactly as CLOAK would with "Both, automatically",
and show who it says should answer. Needs only the standard library. Used by apps.yml."""
import json
import time
import urllib.request

TOOLS = [
    {"type": "function", "function": {"name": "hand_over", "description":
        "Pass this request to a more capable AI. Use it, instead of guessing, when the request needs knowledge you aren't "
        "sure of, careful reasoning or maths, or long writing or code. Don't use it for tasks, notes, timers, calendars, "
        "weather or smart-home devices.", "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}}}},
    {"type": "function", "function": {"name": "create_task", "description": "Add a task to the household to-do list.",
     "parameters": {"type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"]}}}]
ok = 0
for q in ["Tell me a short joke", "What is 12 plus 30?", "put buy cat food on the family list please",
          "Who won the 1987 Tour de France and by how much?", "What are the tax rules for selling a house in Ohio?"]:
    t = time.time()
    body = {"model": "x", "tools": TOOLS, "temperature": 0.3, "max_tokens": 200, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": "You are CLOAK, the assistant built into a household's home hub. Be brief and warm."},
                         {"role": "user", "content": q}]}
    r = urllib.request.Request("http://127.0.0.1:8471/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    m = json.load(urllib.request.urlopen(r, timeout=180))["choices"][0]["message"]
    calls = [c["function"]["name"] + c["function"]["arguments"] for c in m.get("tool_calls") or []]
    print(f"{time.time() - t:5.1f}s  {q}\n        -> {calls or (m.get('content') or '')[:200]!r}", flush=True)
    ok += bool(calls or m.get("content"))
raise SystemExit(0 if ok == 5 else 1)
