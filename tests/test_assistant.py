from datetime import date, datetime, timedelta

import httpx
import pytest

from cloak.modules.assistant import parse_local
from conftest import as_user, json_body

NOW = datetime(2026, 12, 19, 15, 0)  # a Saturday


@pytest.mark.parametrize("text,tool,args", [
    ("Set a timer for 10 minutes", "set_timer", {"seconds": 600, "label": ""}),
    ("timer for five minutes for the eggs", "set_timer", {"seconds": 300, "label": "the eggs"}),
    ("start a 2 hour timer", "set_timer", {"seconds": 7200, "label": ""}),
    ("Set an alarm for 6:30 am", "set_alarm", {"at": "06:30"}),
    ("wake me up at 7pm", "set_alarm", {"at": "19:00"}),
    ("Add task call the plumber", "create_task", {"title": "Call the plumber"}),
    ("remind me to water the plants", "create_task", {"title": "Water the plants"}),
    ("add eggs to my to-do list", "create_task", {"title": "Eggs"}),
    ("Take a note: the boiler code is in the drawer", "create_note",
     {"title": "the boiler code is in the drawer", "body": ""}),
    ("Schedule dinner with Jo tomorrow at 7:30pm", "create_event",
     {"title": "Dinner with Jo", "starts_at": "2026-12-20T19:30"}),
    ("what's on my calendar today", "list_events",
     {"start": "2026-12-19T00:00:00", "end": "2026-12-20T00:00:00"}),
    ("What's the weather like?", "get_weather", {}),
    ("show my tasks", "list_tasks", {}),
    ("Why is the sky blue?", None, None),
])
def test_local_intents(text, tool, args):
    got = parse_local(text, NOW)
    if tool is None:
        assert got is None
    else:
        assert got == (tool, args)


def test_local_command_runs_through_api(client, owner):
    r = client.post("/api/v1/assistant/message", json={"text": "remind me to book the MOT"}).json()
    assert r["source"] == "local" and "Book the MOT" in r["reply"]
    assert [t["title"] for t in client.get("/api/v1/tasks").json()] == ["Book the MOT"]


def test_unknown_question_without_provider_explains(client, owner):
    r = client.post("/api/v1/assistant/message", json={"text": "Tell me a joke"}).json()
    assert r["source"] == "none" and "Settings" in r["reply"]


def test_guest_cannot_create_via_assistant(client, owner):
    guest = as_user(client, "Visitor", "guest")
    r = client.post("/api/v1/assistant/message", json={"text": "add task x"}, headers=guest)
    assert r.status_code == 403  # guests have no assistant:use at all


def _configure_cloud(client, upstream, script):
    client.put("/api/v1/assistant/key", json={"api_key": "sk-ant-test-key-0000"})
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "anthropic"})
    responses = iter(script)

    def handler(request: httpx.Request):
        assert request.headers["x-api-key"] == "sk-ant-test-key-0000"
        return httpx.Response(200, json=next(responses))

    upstream.on("api.anthropic.com", handler)


def test_cloud_tool_use_loop(client, owner, upstream):
    start = (date.today() + timedelta(days=2)).isoformat() + "T18:00"
    _configure_cloud(client, upstream, [
        {"content": [{"type": "text", "text": "Adding it."},
                     {"type": "tool_use", "id": "t1", "name": "create_event",
                      "input": {"title": "Parents evening", "starts_at": start}}]},
        {"content": [{"type": "text", "text": "Done — parents evening is on the calendar."}]},
    ])
    r = client.post("/api/v1/assistant/message", json={"text": "put parents evening in for the day after tomorrow at 6"}).json()
    assert r["source"] == "cloud" and "calendar" in r["reply"]
    assert r["actions"][0]["tool"] == "create_event" and "result" in r["actions"][0]
    second = json_body(upstream.calls[-1])
    assert second["messages"][-1]["content"][0]["type"] == "tool_result"
    assert {t["name"] for t in second["tools"]} >= {"create_task", "delete_task"}


def test_sensitive_tool_needs_confirmation(client, owner, upstream):
    tid = client.post("/api/v1/tasks", json={"title": "Old task"}).json()["id"]
    _configure_cloud(client, upstream, [
        {"content": [{"type": "tool_use", "id": "t1", "name": "delete_task", "input": {"id": tid}}]},
        {"content": [{"type": "text", "text": "I'll delete it once you confirm."}]},
    ])
    r = client.post("/api/v1/assistant/message", json={"text": "delete the old task"}).json()
    assert r["confirm"]["summary"] == f"Delete task #{tid}"
    assert len(client.get("/api/v1/tasks").json()) == 1  # not deleted yet
    c = client.post(f"/api/v1/assistant/confirm/{r['confirm']['pending_id']}", json={"approve": True})
    assert c.status_code == 200
    assert client.get("/api/v1/tasks").json() == []
    again = client.post(f"/api/v1/assistant/confirm/{r['confirm']['pending_id']}", json={"approve": True})
    assert again.status_code == 410


def test_cloud_tools_respect_user_role(client, owner, upstream):
    kid = as_user(client, "Sam", "child")
    _configure_cloud(client, upstream, [{"content": [{"type": "text", "text": "Hi Sam"}]}])
    client.post("/api/v1/assistant/message", json={"text": "hello there"}, headers=kid)
    sent = json_body(upstream.calls[-1])
    assert "Sam" in sent["system"]


def test_provider_errors_are_reported_not_hidden(client, owner, upstream):
    _configure_cloud(client, upstream, [])
    upstream.on("api.anthropic.com", lambda req: httpx.Response(401, json={"error": {"message": "bad key"}}))
    r = client.post("/api/v1/assistant/message", json={"text": "hello there"}).json()
    assert "accept the saved key" in r["reply"]


# ---- on-device model (OpenAI-compatible server such as llama.cpp's llama-server) ----
def _configure_local(client, upstream, script):
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "local"})
    responses = iter(script)
    upstream.on("127.0.0.1", lambda req: httpx.Response(200, json=next(responses)))


def _msg(content=None, tool_calls=None):
    return {"choices": [{"message": {"role": "assistant", "content": content, "tool_calls": tool_calls}}]}


def test_local_model_tool_loop(client, owner, upstream):
    _configure_local(client, upstream, [
        _msg(None, [{"id": "c1", "type": "function",
                     "function": {"name": "create_note", "arguments": '{"title": "Boiler", "body": "Service due in March"}'}}]),
        _msg("<think>ok</think>Saved a note about the boiler."),
    ])
    r = client.post("/api/v1/assistant/message", json={"text": "jot down that the boiler service is due in march"}).json()
    assert r["source"] == "local" and r["reply"] == "Saved a note about the boiler."   # thinking text stripped
    assert client.get("/api/v1/notes").json()[0]["title"] == "Boiler"
    first, second = (json_body(c) for c in upstream.calls[-2:])
    assert first["chat_template_kwargs"] == {"enable_thinking": False}
    assert {t["function"]["name"] for t in first["tools"]} >= {"create_task", "set_timer"}
    assert second["messages"][-1] == {"role": "tool", "tool_call_id": "c1", "content": second["messages"][-1]["content"]}
    assert upstream.calls[-1].url.path == "/v1/chat/completions"


def test_local_model_bad_arguments_reported_to_model(client, owner, upstream):
    _configure_local(client, upstream, [
        _msg(None, [{"id": "c1", "type": "function", "function": {"name": "create_task", "arguments": "{title: oops"}}]),
        _msg("Sorry, I couldn't add that."),
    ])
    r = client.post("/api/v1/assistant/message", json={"text": "put fix the gate on my list please"}).json()
    assert "not valid JSON" in r["actions"][0]["error"]
    assert client.get("/api/v1/tasks").json() == []
    assert "not valid JSON" in json_body(upstream.calls[-1])["messages"][-1]["content"]


def test_local_model_respects_confirmation(client, owner, upstream):
    nid = client.post("/api/v1/notes", json={"title": "Old"}).json()["id"]
    _configure_local(client, upstream, [
        _msg(None, [{"id": "c1", "type": "function", "function": {"name": "delete_note", "arguments": f'{{"id": {nid}}}'}}]),
        _msg("Confirm on screen to delete it."),
    ])
    r = client.post("/api/v1/assistant/message", json={"text": "get rid of the old note"}).json()
    assert r["confirm"]["summary"] == f"Delete note #{nid}"
    assert len(client.get("/api/v1/notes").json()) == 1


def test_local_model_not_running(client, owner, upstream):
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "local"})
    upstream.on("127.0.0.1", lambda req: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    r = client.post("/api/v1/assistant/message", json={"text": "tell me something interesting"}).json()
    assert "isn't running" in r["reply"]
    st = client.get("/api/v1/assistant/local/status").json()
    assert st["running"] is False


def test_local_status_lists_models(client, owner, upstream):
    upstream.on("127.0.0.1", lambda req: httpx.Response(200, json={"data": [{"id": "qwen3-1.7b"}]}))
    assert client.get("/api/v1/assistant/local/status").json() == {
        "url": "http://127.0.0.1:8471/v1", "running": True, "models": ["qwen3-1.7b"]}


def test_local_url_must_stay_in_the_home(client, owner):
    put = lambda v: client.put("/api/v1/system/settings/assistant.local_url", json={"value": v})
    assert put("http://192.168.1.20:11434/v1").status_code == 200      # e.g. Ollama on a home PC
    assert put("http://localhost:8471/v1").status_code == 200
    assert put("https://api.example.com/v1").status_code == 422
    assert put("http://8.8.8.8/v1").status_code == 422
    assert put("ftp://127.0.0.1/").status_code == 422


def test_works_offline_mode_with_local_model(make_client, upstream):
    with make_client(offline=True) as c:
        tok = c.post("/api/v1/auth/setup", json={"name": "A", "pin": "1234"}).json()["token"]
        c.headers["Authorization"] = f"Bearer {tok}"
        _configure_local(c, upstream, [_msg("Hello from the device.")])
        assert c.post("/api/v1/assistant/message", json={"text": "say hi"}).json()["reply"] == "Hello from the device."


# ---- on-device and Claude together, and choosing the Claude model --------------------
KEY = "sk-ant-api03-abcdefghijklmnopqrstuv"


def _both(client, upstream, local, cloud):
    client.put("/api/v1/assistant/key", json={"api_key": KEY})
    assert client.put("/api/v1/system/settings/assistant.provider", json={"value": "both"}).status_code == 200
    local, cloud, asked = iter(local), iter(cloud), []

    def on_cloud(req):
        asked.append(json_body(req)["model"])
        out = next(cloud)
        return out if isinstance(out, httpx.Response) else httpx.Response(200, json=out)

    def on_local(req):
        asked.append("local")
        return httpx.Response(200, json=next(local))
    upstream.on("api.anthropic.com", on_cloud)
    upstream.on("127.0.0.1", on_local)
    return asked


def _text(t):
    return {"content": [{"type": "text", "text": t}]}


def _call(name, args="{}"):
    return _msg(None, [{"id": "c1", "type": "function", "function": {"name": name, "arguments": args}}])


def _ask(client, text):
    return client.post("/api/v1/assistant/message", json={"text": text}).json()


def test_both_easy_question_stays_on_device(client, owner, upstream):
    asked = _both(client, upstream, [_msg("Why did the chicken…")], [])
    r = _ask(client, "tell me a joke")
    assert asked == ["local"] and r["source"] == "local" and r["handed_over"] is False


def test_both_hands_over_when_the_local_model_asks_or_gives_up(client, owner, upstream):
    asked = _both(client, upstream, [_call("hand_over", '{"reason": "unsure"}'), _msg("I'm not sure about that."), _msg("I don't have the information about that race. Let me check that for you.")],
                  [_text("Canberra."), _text("1969.")])
    r = _ask(client, "what is the capital of australia")
    assert r["reply"] == "Canberra." and r["source"] == "cloud" and r["handed_over"] and r["answered_by"] == "Claude Haiku"
    assert _ask(client, "when was the moon landing")["reply"] == "1969."
    assert asked == ["local", "claude-haiku-5-5"] * 2


def test_both_hard_request_goes_straight_to_claude(client, owner, upstream):
    asked = _both(client, upstream, [], [_text("def f(): …"), _text("QED")])
    _ask(client, "write a python script that renames my photos")
    _ask(client, "prove that the algorithm is optimal, in depth")
    assert asked == ["claude-sonnet-5-6", "claude-opus-5-6"]


def test_both_does_not_repeat_what_was_already_done(client, owner, upstream):
    asked = _both(client, upstream, [_call("create_note", '{"title": "Paint", "body": "blue"}'), _call("hand_over")],
                  [_text("Noted, and here's the rest.")])
    r = _ask(client, "jot down blue paint and then tell me about pigments")
    assert r["reply"] == "Noted, and here's the rest." and asked == ["local", "local", "claude-haiku-5-5"]
    sent = json_body(upstream.calls[-1])["system"]
    assert "Do not do these again: create_note" in sent and len(client.get("/api/v1/notes").json()) == 1


def test_both_uses_claude_when_the_device_model_is_down_and_vice_versa(client, owner, upstream):
    _both(client, upstream, [], [_text("Hi from Claude")])
    upstream.on("127.0.0.1", lambda req: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    assert _ask(client, "say hi")["reply"] == "Hi from Claude"
    client.delete("/api/v1/assistant/key")
    upstream.on("127.0.0.1", lambda req: httpx.Response(200, json=_msg("Hi from here")))
    assert _ask(client, "write an essay about bees")["reply"] == "Hi from here"      # no key: device only


def test_claude_moves_up_a_size_only_when_needed(client, owner, upstream):
    asked = _both(client, upstream, [], [
        {"content": [{"type": "tool_use", "id": "t", "name": "hand_over", "input": {}}]}, _text("Better answer"),
        httpx.Response(529, json={}), _text("Sonnet stepped in"), httpx.Response(401, json={})])
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "anthropic"})
    assert _ask(client, "what is a monad")["answered_by"] == "Claude Sonnet"
    assert _ask(client, "what is a functor")["reply"] == "Sonnet stepped in"
    assert "accept the saved key" in _ask(client, "what is a groupoid")["reply"]       # doesn't try the others
    assert asked == ["claude-haiku-5-5", "claude-sonnet-5-6"] * 2 + ["claude-haiku-5-5"]


def test_a_fixed_model_is_respected(client, owner, upstream):
    asked = _both(client, upstream, [], [_text("ok")])
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "anthropic"})
    client.put("/api/v1/system/settings/assistant.model", json={"value": "claude-opus-5-6"})
    _ask(client, "say hi")
    assert asked == ["claude-opus-5-6"]
    assert "hand_over" not in {t["name"] for t in json_body(upstream.calls[-1])["tools"]}


def test_key_is_checked_before_it_is_saved(client, owner, upstream):
    upstream.on("api.anthropic.com", lambda req: httpx.Response(200 if req.headers["x-api-key"] == KEY else 401, json={}))
    bad = client.put("/api/v1/assistant/key", json={"api_key": "sk-ant-wrong-key-000"})
    assert bad.status_code == 422 and not client.get("/api/v1/assistant/config").json()["has_key"]
    assert client.put("/api/v1/assistant/key", json={"api_key": KEY}).json()["verified"] is True
    assert client.post("/api/v1/assistant/key/check").json()["verified"] is True


@pytest.mark.parametrize("raw", [KEY.encode() + b"\r\n", b"\xef\xbb\xbf" + KEY.encode(), KEY.encode("utf-16"), b"my key: " + KEY.encode()])
def test_key_from_the_usb_stick(client, owner, upstream, raw):
    import asyncio
    a = client.app.state.core.modules["assistant"]
    f = client.app.state.core.config.data_dir / "claude-key.incoming"
    f.write_bytes(raw)
    take = lambda: asyncio.run(a.take_incoming_key())
    assert take() == "wait" and f.exists()                    # no answer from Anthropic: keep it for later
    upstream.on("api.anthropic.com", lambda req: httpx.Response(200 if req.headers["x-api-key"] == KEY else 401, json={}))
    assert take() == "ok" and not f.exists() and take() == "none"
    cfg = client.get("/api/v1/assistant/config").json()
    assert cfg["has_key"] and cfg["provider"] == "both"
    assert client.get("/api/v1/notifications").json()[0]["title"] == "Claude is connected"
    f.write_text("sk-ant-api03-this-one-is-revoked-000")
    assert take() == "bad" and not f.exists()
    assert "doesn't work" in client.get("/api/v1/notifications").json()[0]["title"]


def _refuse(status, message):
    return lambda req: httpx.Response(status, json={"type": "error", "error": {"type": "x", "message": message}})


@pytest.mark.parametrize("status,message,says", [
    (401, "invalid x-api-key", "it has expired"),
    (403, "The account linked to this API key does not have permission for this endpoint.", "doesn't let it use Claude"),
])
def test_a_refused_key_says_why(client, owner, upstream, status, message, says):
    upstream.on("api.anthropic.com", _refuse(status, message))
    d = client.put("/api/v1/assistant/key", json={"api_key": KEY})
    assert d.status_code == 422 and says in d.json()["detail"] and message in d.json()["detail"] and KEY not in d.text


def test_admin_keys_and_other_keys_are_named(client, owner, upstream):
    upstream.on("api.anthropic.com", _refuse(401, "x-api-key header is required"))
    assert "Admin key" in client.put("/api/v1/assistant/key", json={"api_key": "sk-ant-admin01-abcdefghijkl"}).json()["detail"]
    assert "start with sk-ant-" in client.put("/api/v1/assistant/key", json={"api_key": "sk-proj-abcdefghijkl"}).json()["detail"]


def test_key_for_several_workspaces(client, owner, upstream):
    ws, seen = "wrkspc_01AbCdEfGhJkLmNpQrStUvWx", []

    def on(req):
        seen.append(req.headers.get("anthropic-workspace-id"))
        if seen[-1] != ws:
            return _refuse(400, "This API key is not scoped to a workspace, so this request must include the anthropic-workspace-id header")(req)
        return httpx.Response(200, json=_text("ok"))
    upstream.on("api.anthropic.com", on)
    d = client.put("/api/v1/assistant/key", json={"api_key": KEY})
    assert d.status_code == 422 and d.json()["needs_workspace"]
    assert client.put("/api/v1/assistant/key", json={"api_key": KEY, "workspace_id": "main"}).status_code == 422
    assert client.put("/api/v1/assistant/key", json={"api_key": KEY, "workspace_id": ws}).json()["verified"] is True
    client.put("/api/v1/system/settings/assistant.provider", json={"value": "anthropic"})
    _ask(client, "say hi")
    assert seen[-1] == ws                                                    # real questions send it too


def test_a_key_without_credit_is_saved_with_the_reason(client, owner, upstream):
    upstream.on("api.anthropic.com", _refuse(400, "Your credit balance is too low to access the Anthropic API."))
    d = client.put("/api/v1/assistant/key", json={"api_key": KEY}).json()
    assert d["has_key"] and "credit balance is too low" in d["reason"]


def test_a_pasted_key_is_tidied(client, owner, upstream):
    upstream.on("api.anthropic.com", lambda req: httpx.Response(200 if req.headers["x-api-key"] == KEY else 401, json={}))
    messy = " \u200b" + KEY[:20] + "\r\n  " + KEY[20:] + "\u00a0\n"
    assert client.put("/api/v1/assistant/key", json={"api_key": messy}).json()["verified"] is True


def test_the_saved_key_can_be_seen_by_its_owner_only(client, owner):
    client.put("/api/v1/assistant/key", json={"api_key": KEY})
    hint = client.get("/api/v1/assistant/config").json()["key_hint"]
    assert hint == f"sk-ant-api03-…{KEY[-4:]} ({len(KEY)} characters)"
    assert client.post("/api/v1/assistant/key/show", json={"pin": "9999"}).status_code == 403
    r = client.post("/api/v1/assistant/key/show", json={"pin": "1234"})
    assert r.json()["api_key"] == KEY and r.headers["cache-control"] == "no-store"
    kid = as_user(client, "Kid", "adult")
    assert client.get("/api/v1/assistant/config", headers=kid).json()["key_hint"] == ""
    assert client.post("/api/v1/assistant/key/show", json={"pin": "1234"}, headers=kid).status_code == 403
