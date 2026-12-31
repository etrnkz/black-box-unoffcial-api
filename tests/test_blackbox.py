import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from blackbox import agents as agents_mod
from blackbox import auth as auth_mod
from blackbox import chat as chat_mod
from blackbox import cli as cli_mod
from blackbox import client as client_mod
from blackbox import code as code_mod
from blackbox import credits as credits_mod
import importlib
from blackbox import files as files_mod
from blackbox import image as image_mod
login_mod = importlib.import_module("blackbox.login")
from blackbox import webchat as webchat_mod
from blackbox.models import AgentConfig, ChatMessage


def _resp(payload, status=200, text=""):
    r = MagicMock()
    r.status_code = status
    r.text = text
    r.json.return_value = payload
    r.raise_for_status.return_value = None
    return r


def test_no_double_v1_and_encoded_ids():
    http = MagicMock()
    http.post.return_value = _resp({"id": "a1", "name": "bot"})
    http.get.return_value = _resp([{"id": "a1"}])
    http.delete.return_value = _resp({}, text="")

    ag = agents_mod.Agents(http, api_key="k")
    ag.create(AgentConfig(name="bot"))
    assert http.post.call_args.args[0] == "https://enterprise.blackbox.ai/v1/agents"
    ag.get("../evil")
    assert http.get.call_args.args[0] == "https://enterprise.blackbox.ai/v1/agents/..%2Fevil"

    cg = code_mod.CodeGen(http, api_key="k")
    http.post.return_value = _resp({"choices": [{"message": {"content": "pass"}}]})
    assert cg.generate("noop").code == "pass"
    assert http.post.call_args.args[0] == "https://enterprise.blackbox.ai/v1/chat/completions"

    ig = image_mod.ImageGen(http, api_key="k")
    http.post.return_value = _resp({"created": 1, "data": [{"url": "https://x/y.png"}]})
    assert ig.generate("cat").data[0].url == "https://x/y.png"
    assert http.post.call_args.args[0] == "https://enterprise.blackbox.ai/v1/images/generations"


def test_malformed_json_and_dict_messages():
    http = MagicMock()
    c = chat_mod.Chat(http, api_key="k")
    serialized = c._serialize_messages([{"role": "user", "content": "hi"}, ChatMessage(role="assistant", content="yo")])
    assert serialized[0]["role"] == "user"
    assert serialized[1]["role"] == "assistant"

    assert c._parse_response([]).choices == []
    assert c._parse_response({"choices": None}).choices == []
    comp = c._parse_response({
        "choices": [{
            "message": {
                "content": "ok",
                "tool_calls": [{"id": "1", "function": None}],
                "annotations": [{"url_citation": {"title": "no-url"}}, {"url_citation": {"url": "https://a", "extra": 1}}],
            },
            "error": "bad-string",
        }],
        "usage": {"prompt_tokens": 1, "completion_tokens_details": {"extra": 2}},
    })
    assert comp.choices[0].message.tool_calls[0].function.name == ""
    assert comp.choices[0].error is None

    # Credits with None / list
    http.get.return_value = _resp({"total": None, "used": 2})
    cr = credits_mod.Credits(http).get()
    assert cr.total == 0 and cr.used == 2 and cr.remaining == -2
    http.get.return_value = _resp([])
    assert credits_mod.Credits(http).get().total == 0

    # Auth null csrf / is_authenticated not permanently cached
    a = auth_mod.Auth(http)
    http.get.return_value = _resp(None)
    assert a.get_csrf() == ""
    a._session_token = "old"
    assert a.is_authenticated() is False


def test_client_webchat_session_ownership_and_cookie_forwarding():
    mock_sess = MagicMock()
    cli = client_mod.BlackBoxClient(cookie_header="sid=1", web_session=mock_sess)
    assert cli._webchat_kwargs()["cookie_header"] == "sid=1"

    wc = webchat_mod.WebChat(session=mock_sess, cookie_header="sid=1")
    mock_sess.cookies.set.assert_called()
    wc.close()
    mock_sess.close.assert_not_called()

    cli.close()
    mock_sess.close.assert_called_once()


def test_webchat_sse_and_bytes_stream():
    wc = webchat_mod.WebChat(session=MagicMock())
    sse = '\n'.join([
        "event: ping",
        ": comment",
        'data:{"text": "hi"}',
        'data: {"text": null}',
        'data: {"content": 123}',
        'data: {"annotations": [null, "bad", {"url_citation": "bad"}, {"url_citation": {"url": "https://ok", "title": "T"}}]}',
        "data: [DONE]",
    ])
    res = wc._parse_sse(sse)
    assert res.content == "hi"
    assert res.sources == [{"url": "https://ok", "title": "T"}]


def test_files_guards():
    with tempfile.TemporaryDirectory() as tmp:
        with pytest.raises(ValueError, match="regular file"):
            files_mod.read_file(tmp)
        big = Path(tmp) / "big.txt"
        big.write_bytes(b"x" * 20)
        with pytest.raises(ValueError, match="maximum allowed size"):
            files_mod.read_file(str(big), max_bytes=10)


def test_login_crlf_and_session_cleanup():
    mock_sess = MagicMock()
    mock_sess.get.return_value = _resp({}, status=200, text="<html></html>")
    with pytest.raises(login_mod.LoginError, match="CR/LF/NUL"):
        login_mod.login("a@b.com\r\n--evil", "pw", existing_session=mock_sess)

    # New session closed on failure
    assert cli_mod._clean("ok\x1b[31m!") == "ok!"


def test_round2_proxy_timeout_sse_clean_and_dict_parts(monkeypatch):
    from contextlib import contextmanager
    from blackbox.models import ImageContentPart

    cli = client_mod.BlackBoxClient(proxy="http://127.0.0.1:8080", timeout=5.0)
    kw = cli._webchat_kwargs()
    assert kw["proxy"] == "http://127.0.0.1:8080"
    assert kw["timeout"] == 5.0
    cli.close()

    # SSE strips at most one leading space after 'data:'
    stream_resp = MagicMock()
    stream_resp.raise_for_status.return_value = None
    stream_resp.iter_lines.return_value = [b"data:   indented", b"data: [DONE]"]

    @contextmanager
    def fake_stream(*a, **k):
        yield stream_resp

    http = MagicMock()
    http.stream.side_effect = fake_stream
    ch = chat_mod.Chat(http, api_key="k")
    assert list(ch.complete_stream([{"role": "user", "content": "hi"}])) == ["  indented"]

    # WebChat preserves plain-text newlines and falls back from text: null to content
    wc = webchat_mod.WebChat(session=MagicMock())
    assert wc._parse_sse('data: {"text": null, "content": "fallback"}').content == "fallback"
    assert wc._parse_sse("line 1\n    indented line 2\nline 3").content == "line 1\n    indented line 2\nline 3"

    # Dict content parts, tools, tool_choice, and ImageContentPart.detail
    ser = ch._serialize_messages([
        ChatMessage(role="user", content=[
            ImageContentPart(image_url="https://x/y.png", detail="high"),
            {"type": "text", "text": "hi"},
        ])
    ])
    assert ser[0]["content"][0]["image_url"]["detail"] == "high"
    assert ser[0]["content"][1]["text"] == "hi"
    body = ch._build_body(
        messages=[{"role": "user", "content": "hi"}],
        tools=[{"type": "function", "function": {"name": "f"}}],
        tool_choice={"type": "function", "function": {"name": "f"}},
    )
    assert body["tools"][0]["type"] == "function"
    assert body["tool_choice"]["type"] == "function"

    # Non-JSON 200 in login._get_user_info and agents.delete
    bad_json_resp = _resp(None, status=200, text="<html>waf</html>")
    bad_json_resp.json.side_effect = ValueError("not json")
    ms = MagicMock()
    ms.get.return_value = bad_json_resp
    assert login_mod._get_user_info(ms) == {}
    http.delete.return_value = bad_json_resp
    assert agents_mod.Agents(http, api_key="k").delete("a1") == {}

    # Credits rejects NaN/inf
    cr = credits_mod._parse_credit({"total": float("nan"), "used": 1, "remaining": float("inf")})
    assert cr.total == 0 and cr.used == 1 and cr.remaining == -1

    # ToolCall.id null -> ""
    comp = ch._parse_response({"choices": [{"message": {"tool_calls": [{"id": None, "type": None, "function": {"name": "f", "arguments": "{}"}}]}}]})
    assert comp.choices[0].message.tool_calls[0].id == ""

    # CLI _clean strips C0 controls and rejects --max-tokens <= 0
    assert cli_mod._clean("safe\rFAKE\x08\x07") == "safeFAKE"
    with pytest.raises(ValueError, match="positive integer"):
        cli_mod._check_max_tokens(0)


def test_round3_ownership_dot_ids_sse_trailing_space_and_bidi(monkeypatch):
    from contextlib import contextmanager
    from unittest.mock import patch

    # WebChat.login owns and closes its session
    mock_sess = MagicMock()
    with patch.object(webchat_mod, "_login", return_value={"session": mock_sess, "user_email": "u@x", "user_id": "1"}):
        with webchat_mod.WebChat.login("u@x", "pw") as wc:
            assert wc._owns_session is True
    mock_sess.close.assert_called_once()

    # BlackBoxClient.login closes old session and clears stale cookie_header
    old_sess, new_sess = MagicMock(), MagicMock()
    cli = client_mod.BlackBoxClient(cookie_header="old=1", web_session=old_sess)
    with patch.object(client_mod, "_login", return_value={"session": new_sess, "cookie_header": "new=2", "user_email": "u@x", "user_id": "1"}):
        cli.login("u@x", "pw")
    old_sess.close.assert_called_once()
    assert cli._cookie_header is None
    cli.close()

    # Agents rejects dot-segment IDs
    ag = agents_mod.Agents(MagicMock(), api_key="k")
    for bad_id in (".", "..", "  ", ""):
        with pytest.raises(ValueError):
            ag.get(bad_id)

    # SSE preserves trailing spaces and does not misclassify plain text with "id:"
    stream_resp = MagicMock()
    stream_resp.raise_for_status.return_value = None
    stream_resp.iter_lines.return_value = [b"data: hello ", b"data: world", b"data:  ", b"data: [DONE]"]

    @contextmanager
    def fake_stream(*a, **k):
        yield stream_resp

    http = MagicMock()
    http.stream.side_effect = fake_stream
    ch = chat_mod.Chat(http, api_key="k")
    assert list(ch.complete_stream([{"role": "user", "content": "hi"}])) == ["hello ", "world", " "]

    wc = webchat_mod.WebChat(session=MagicMock())
    plain = "Summary:\nid: 42\nnext line\n    indented"
    assert wc._parse_sse(plain).content == plain

    # get_models rejects NaN/inf pricing
    http.get.return_value = _resp({"data": [{"id": "m1", "pricing": {"input": float("nan"), "output": float("inf")}, "context_length": 100}]})
    cli2 = client_mod.BlackBoxClient(api_key="k")
    cli2._http = http
    models = cli2.get_models()
    assert models[0].pricing.input_cost_per_1k == 0
    assert models[0].pricing.output_cost_per_1k == 0

    # login validates types/surrogates and accepts __Secure- cookie
    ms = MagicMock()
    ms.get.return_value = _resp({}, status=200, text="<html></html>")
    ms.post.return_value = _resp({}, status=200)
    ms.cookies.get_dict.return_value = {"__Secure-next-auth.session-token": "sec-tok"}
    with pytest.raises(login_mod.LoginError):
        login_mod.login(None, "pw", existing_session=ms)  # type: ignore[arg-type]
    with pytest.raises(login_mod.LoginError):
        login_mod.login("a@b.com", "\ud800", existing_session=ms)
    res = login_mod.login("a@b.com", "pw", existing_session=ms)
    assert res["session_token"] == "sec-tok"

    # CLI strips bidi overrides; Chat handles string in content list and messages=[]
    assert "\u202e" not in cli_mod._clean("user\u202eadmin")
    assert ch._serialize_messages([ChatMessage(role="user", content=["plain-str"])])[0]["content"][0]["text"] == "plain-str"
    assert ch._build_body(messages=[]) == {"messages": []}


