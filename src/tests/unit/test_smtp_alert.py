"""Unit tests for email alerts"""

import os
from unittest import mock
import pytest

from restic_compose_backup.alerts import smtp

pytestmark = pytest.mark.unit

ENV = {
    "EMAIL_HOST": "smtp.example.com",
    "EMAIL_PORT": "465",
    "EMAIL_HOST_USER": "login@example.com",
    "EMAIL_HOST_PASSWORD": "secret",
    "EMAIL_SEND_TO": "admin@example.com",
}


def create_alert(**env):
    with mock.patch.dict(os.environ, {**ENV, **env}, clear=True):
        return smtp.SMTPAlert.create_from_env()


@pytest.mark.parametrize(
    ("env", "sender"),
    [
        ({"EMAIL_SEND_FROM": "backup@example.com"}, "backup@example.com"),
        ({"EMAIL_SEND_FROM": ""}, "login@example.com"),
        ({}, "login@example.com"),
    ],
)
def test_sender(env, sender):
    with mock.patch.object(smtp.smtplib, "SMTP_SSL") as smtp_ssl:
        create_alert(**env).send(subject="Test", body="Hello")

    server = smtp_ssl.return_value
    server.login.assert_called_once_with("login@example.com", "secret")
    from_addr, to_addr, message = server.sendmail.call_args.args
    assert from_addr == sender
    assert to_addr == ["admin@example.com"]
    assert f"From: {sender}\n" in message


def test_multiple_recipients_are_separated_by_commas():
    alert = create_alert(EMAIL_SEND_TO="a@example.com, b@example.com,")
    assert alert.to_addr == ["a@example.com", "b@example.com"]


@pytest.mark.parametrize("send_to", ["", " ", ","])
def test_email_is_off_without_recipients(send_to):
    assert create_alert(EMAIL_SEND_TO=send_to) is None
