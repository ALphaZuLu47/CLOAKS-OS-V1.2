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
    assert "rejected the API key" in r["reply"]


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
