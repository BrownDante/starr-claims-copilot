import socket

import httpx
import pytest

from worker import processor


class FakeConnection:
    def __init__(self):
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, _query, params):
        self.params = params


def test_failure_reason_does_not_store_exception_details(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(processor, "connect", lambda: connection)
    request = httpx.Request(
        "GET", "https://tunnel.example/claim?token=private&name=patient"
    )
    response = httpx.Response(502, request=request)
    error = httpx.HTTPStatusError(
        "private document data", request=request, response=response
    )
    claim = {"claim_id": "job-test", "attempt_count": 3, "max_attempts": 3}

    processor._fail(claim, error)

    assert connection.params[0] == "failed"
    assert connection.params[3] == "Document server returned HTTP 502"
    assert "private" not in connection.params[3]
    assert "tunnel.example" not in connection.params[3]


def test_failure_log_includes_job_stage_type_and_traceback_without_message(capsys):
    sensitive_message = "patient name https://tunnel.example/?secret=value"
    claim = {
        "claim_id": "job-test",
        "progress_stage": "downloading",
    }

    try:
        raise RuntimeError(sensitive_message)
    except RuntimeError as error:
        processor._log_job_failure(claim, error)

    output = capsys.readouterr().out
    assert "job_id=job-test" in output
    assert "stage=downloading" in output
    assert "exception_type=RuntimeError" in output
    assert "Traceback (most recent call last):" in output
    assert sensitive_message not in output
    assert "tunnel.example" not in output
    assert "secret=value" not in output


def test_unresolvable_document_host_has_safe_failure_reason(monkeypatch):
    def fail_resolution(*_args, **_kwargs):
        raise socket.gaierror("sensitive resolver detail")

    monkeypatch.setattr(processor.socket, "getaddrinfo", fail_resolution)

    with pytest.raises(processor.DocumentHostResolutionError) as error:
        processor._validate_url("https://tunnel.example/private-document.pdf")

    assert str(error.value) == "Unable to resolve document host"
    assert processor._failure_reason(error.value) == "Unable to resolve document host"
