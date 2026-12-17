"""Unit tests for SendEmailNode (smtplib mocked) and built-in node edge cases."""
from __future__ import annotations

import asyncio
import ipaddress
import smtplib
from uuid import uuid4

import httpx
import pytest

from app.contracts import Envelope, ErrorCode, TriggerPayload, TriggerType
from app.contracts.params import (
    ConditionParams,
    DataProcessingParams,
    HttpRequestParams,
    SendEmailParams,
)
from app.nodes.base import NodeContext, NodeFailure
from app.nodes.builtin import (
    ConditionNode,
    DataProcessingNode,
    HttpRequestNode,
    SendEmailNode,
    _evaluate_condition,
)


def _make_ctx(credential: dict | None = None) -> NodeContext:
    class _Creds:
        async def get(self, _cred_id: str) -> dict:
            return dict(credential or {})

    return NodeContext(
        execution_id=str(uuid4()),
        workflow_id=str(uuid4()),
        user_id=str(uuid4()),
        node_id="node1",
        attempt=1,
        trigger=TriggerPayload(type=TriggerType.MANUAL, data={}),
        node_outputs={},
        credentials=_Creds(),
    )


class _RecordingSMTP:
    def __init__(self, host, port, timeout=None, context=None, *, exc_on_login=None, exc_on_send=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.context = context
        self.calls: list[tuple] = []
        self.sent_messages = []
        self._exc_on_login = exc_on_login
        self._exc_on_send = exc_on_send

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def ehlo(self):
        self.calls.append(("ehlo",))

    def starttls(self, context=None):
        self.calls.append(("starttls", context is not None))

    def login(self, username, password):
        self.calls.append(("login", username, password))
        if self._exc_on_login is not None:
            raise self._exc_on_login

    def send_message(self, message):
        self.calls.append(("send_message", message["To"], message["From"], message["Subject"]))
        if self._exc_on_send is not None:
            raise self._exc_on_send
        self.sent_messages.append(message)


def test_send_email_plain_smtp_with_starttls(monkeypatch):
    instances: list[_RecordingSMTP] = []

    def smtp_factory(host, port, timeout=None):
        inst = _RecordingSMTP(host, port, timeout=timeout)
        instances.append(inst)
        return inst

    monkeypatch.setattr("app.nodes.builtin.smtplib.SMTP", smtp_factory)
    cred = {
        "host": "smtp.example.com",
        "port": 587,
        "username": "bot@example.com",
        "password": "app-password",
        "starttls": True,
        "from_address": "noreply@example.com",
    }
    params = SendEmailParams(
        credential_id="cred-1",
        to="dest@example.com",
        subject="Order Update",
        body="Shipped!",
    )

    result = asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(cred)))

    assert result.status == "success"
    data = result.outputs["main"].first()
    assert data["sent"] is True
    assert data["to"] == "dest@example.com"
    assert data["message_id"]
    assert len(instances) == 1
    assert instances[0].host == "smtp.example.com"
    assert instances[0].port == 587
    assert instances[0].calls == [
        ("ehlo",),
        ("starttls", True),
        ("ehlo",),
        ("login", "bot@example.com", "app-password"),
        ("send_message", "dest@example.com", "noreply@example.com", "Order Update"),
    ]


def test_send_email_plain_smtp_without_starttls(monkeypatch):
    instances: list[_RecordingSMTP] = []

    def smtp_factory(host, port, timeout=None):
        inst = _RecordingSMTP(host, port, timeout=timeout)
        instances.append(inst)
        return inst

    monkeypatch.setattr("app.nodes.builtin.smtplib.SMTP", smtp_factory)
    cred = {
        "host": "mailpit",
        "port": 1025,
        "username": "demo",
        "password": "pw",
        "starttls": False,
    }
    params = SendEmailParams(
        credential_id="cred-1",
        to="user@example.com",
        from_address="custom@example.com",
        subject="Plain",
        body="No TLS",
    )

    result = asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(cred)))

    assert result.status == "success"
    assert ("starttls", True) not in instances[0].calls
    assert ("send_message", "user@example.com", "custom@example.com", "Plain") in instances[0].calls


def test_send_email_ssl_mode_uses_smtp_ssl(monkeypatch):
    instances: list[_RecordingSMTP] = []

    def ssl_factory(host, port, timeout=None, context=None):
        inst = _RecordingSMTP(host, port, timeout=timeout, context=context)
        instances.append(inst)
        return inst

    monkeypatch.setattr("app.nodes.builtin.smtplib.SMTP_SSL", ssl_factory)
    cred = {
        "host": "smtp.example.com",
        "port": 465,
        "username": "ssl@example.com",
        "password": "secret",
        "use_ssl": True,
        "timeout_seconds": 15,
    }
    params = SendEmailParams(
        credential_id="cred-1",
        to="dest@example.com",
        subject="SSL Subject",
        body="Secure body",
    )

    result = asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(cred)))

    assert result.status == "success"
    assert len(instances) == 1
    assert instances[0].port == 465
    assert instances[0].timeout == 15
    assert instances[0].context is not None
    assert instances[0].calls == [
        ("login", "ssl@example.com", "secret"),
        ("send_message", "dest@example.com", "ssl@example.com", "SSL Subject"),
    ]


def test_send_email_auth_failure_is_non_retryable(monkeypatch):
    def smtp_factory(host, port, timeout=None):
        return _RecordingSMTP(
            host,
            port,
            timeout=timeout,
            exc_on_login=smtplib.SMTPAuthenticationError(535, b"Invalid credentials"),
        )

    monkeypatch.setattr("app.nodes.builtin.smtplib.SMTP", smtp_factory)
    cred = {"host": "smtp.example.com", "username": "u", "password": "bad"}
    params = SendEmailParams(credential_id="c1", to="a@example.com", subject="Hi", body="Body")

    with pytest.raises(NodeFailure) as exc_info:
        asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(cred)))

    assert exc_info.value.code == ErrorCode.EMAIL_ERROR
    assert exc_info.value.retryable is False
    assert "rejected" in exc_info.value.message


@pytest.mark.parametrize(
    "exc",
    [
        TimeoutError("timed out"),
        OSError("connection reset"),
        smtplib.SMTPServerDisconnected("connection unexpectedly closed"),
    ],
)
def test_send_email_timeout_and_transport_errors_are_retryable(monkeypatch, exc):
    def smtp_factory(host, port, timeout=None):
        return _RecordingSMTP(host, port, timeout=timeout, exc_on_send=exc)

    monkeypatch.setattr("app.nodes.builtin.smtplib.SMTP", smtp_factory)
    cred = {"host": "smtp.example.com", "username": "u", "password": "pw"}
    params = SendEmailParams(credential_id="c1", to="a@example.com", subject="Hi", body="Body")

    with pytest.raises(NodeFailure) as exc_info:
        asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(cred)))

    assert exc_info.value.code == ErrorCode.EMAIL_ERROR
    assert exc_info.value.retryable is True


@pytest.mark.parametrize(
    "bad_cred",
    [
        {"username": "u", "password": "p"},
        {"host": "smtp.example.com", "password": "p"},
        {"host": "smtp.example.com", "username": "u", "password": ""},
        {"host": "smtp.example.com", "username": "u", "password": "p", "port": "not-an-int"},
        {"host": "smtp.example.com", "username": "u", "password": "p", "timeout_seconds": "bad"},
    ],
)
def test_send_email_rejects_incomplete_or_invalid_credential(bad_cred):
    params = SendEmailParams(credential_id="c1", to="a@example.com", subject="Hi", body="Body")

    with pytest.raises(NodeFailure) as exc_info:
        asyncio.run(SendEmailNode().execute(Envelope.empty(), params, _make_ctx(bad_cred)))

    assert exc_info.value.code == ErrorCode.CREDENTIAL_ERROR
    assert exc_info.value.retryable is False


def test_data_processing_parse_json_validation_errors():
    node = DataProcessingNode()
    params = DataProcessingParams(operation="parse_json", source_key="raw")

    with pytest.raises(NodeFailure) as non_str:
        asyncio.run(node.execute(Envelope.of({"raw": 123}), params, _make_ctx()))
    assert non_str.value.code == ErrorCode.VALIDATION_ERROR

    with pytest.raises(NodeFailure) as bad_json:
        asyncio.run(node.execute(Envelope.of({"raw": "{broken"}), params, _make_ctx()))
    assert bad_json.value.code == ErrorCode.VALIDATION_ERROR


@pytest.mark.parametrize(
    ("left", "op", "right", "expected"),
    [
        ("a", "equals", "a", True),
        ("a", "not_equals", "b", True),
        ("hello world", "contains", "world", True),
        (5, "gte", 5, True),
        (3, "lt", 5, True),
        (5, "lte", 5, True),
        ("", "is_empty", None, True),
        ([], "is_empty", None, True),
        ("x", "is_not_empty", None, True),
    ],
)
def test_condition_node_operators_and_edge_cases(left, op, right, expected):
    assert _evaluate_condition(left, op, right) is expected

    node = ConditionNode()
    empty_res = asyncio.run(
        node.execute(Envelope.empty(), ConditionParams(left="a", operator="equals", right="a"), _make_ctx())
    )
    assert empty_res.outputs == {}

    with pytest.raises(NodeFailure) as incomparable:
        asyncio.run(
            node.execute(
                Envelope.of({"x": 1}),
                ConditionParams(left="text", operator="gt", right=5),
                _make_ctx(),
            )
        )
    assert incomparable.value.code == ErrorCode.VALIDATION_ERROR

    with pytest.raises(ValueError, match="unsupported condition operator"):
        _evaluate_condition(1, "unknown_op", 2)


def test_http_request_handles_timeout_request_error_and_streaming_size_limit(monkeypatch):
    async def resolve_public(_host, _port):
        return [ipaddress.ip_address("93.184.216.34")]

    monkeypatch.setattr("app.nodes.builtin._resolve_host_addresses", resolve_public)
    original_client = httpx.AsyncClient

    def timeout_factory(**kwargs):
        def handler(_req):
            raise httpx.ReadTimeout("slow server")

        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.nodes.builtin.httpx.AsyncClient", timeout_factory)
    monkeypatch.setenv("FLOWBRIDGE_HTTP_MAX_RESPONSE_BYTES", "not-a-number")
    with pytest.raises(NodeFailure) as timeout_err:
        asyncio.run(
            HttpRequestNode().execute(
                Envelope.empty(),
                HttpRequestParams(url="https://service.test/slow"),
                _make_ctx(),
            )
        )
    assert timeout_err.value.code == ErrorCode.HTTP_ERROR
    assert timeout_err.value.retryable is True

    def connect_err_factory(**kwargs):
        def handler(_req):
            raise httpx.ConnectError("refused")

        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.nodes.builtin.httpx.AsyncClient", connect_err_factory)
    with pytest.raises(NodeFailure) as conn_err:
        asyncio.run(
            HttpRequestNode().execute(
                Envelope.empty(),
                HttpRequestParams(url="https://service.test/down"),
                _make_ctx(),
            )
        )
    assert conn_err.value.code == ErrorCode.HTTP_ERROR
    assert conn_err.value.retryable is True

    class _ChunkedStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"a" * 600
            yield b"b" * 600

    def oversized_stream_factory(**kwargs):
        def handler(_req):
            return httpx.Response(200, headers={"content-length": "invalid"}, stream=_ChunkedStream())

        return original_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setenv("FLOWBRIDGE_HTTP_MAX_RESPONSE_BYTES", "1024")
    monkeypatch.setattr("app.nodes.builtin.httpx.AsyncClient", oversized_stream_factory)
    with pytest.raises(NodeFailure) as stream_err:
        asyncio.run(
            HttpRequestNode().execute(
                Envelope.empty(),
                HttpRequestParams(url="https://service.test/huge"),
                _make_ctx(),
            )
        )
    assert stream_err.value.code == ErrorCode.HTTP_ERROR
    assert "1024 byte limit" in stream_err.value.message
