"""
Redaction helpers for log output.

Secrets commonly leak via upstream library exception messages that embed the
full request URI (e.g. googleapiclient HttpError repr includes self.uri,
which carries the developer key as a `key=` query parameter).

This module provides:

- redact_secrets(text) -- scrub `key=` and token-shaped query parameters
  from an arbitrary string. Safe to apply to any log/debug payload.
- SecretRedactionFilter -- a logging.Filter that applies the same redaction
  to formatted log records so no handler can emit the raw secret.
"""
from __future__ import annotations

import logging
import re

# Query-string parameters whose values should never appear in logs.
# Values are matched up to the next '&' or whitespace boundary.
_SENSITIVE_QS_KEYS = (
    "key",
    "api_key",
    "apikey",
    "access_token",
    "accesstoken",
    "token",
    "id_token",
    "refresh_token",
    "client_secret",
    "password",
    "authorization",
    "auth",
    "signature",
    "sig",
)

# Match ?key=... or &key=... (and the other sensitive names) up to the next
# &, whitespace, quote, or angle-bracket (HttpError prints ...> at the end).
_QS_REDACT_RE = re.compile(
    r"(?i)([?&](?:" + "|".join(_SENSITIVE_QS_KEYS) + r")=)([^&\s\"'<>]+)"
)

# Bearer / Basic style credentials in free text.
_BEARER_RE = re.compile(r"(?i)(Bearer|Basic)\s+([A-Za-z0-9._\-+/=]{8,})")

_REDACTED = "[REDACTED]"


def redact_secrets(text):
    """Return text with secret-like substrings replaced by [REDACTED].

    Idempotent and safe on non-string inputs (returned unchanged if not str).
    """
    if not isinstance(text, str) or not text:
        return text
    text = _QS_REDACT_RE.sub(lambda m: f"{m.group(1)}{_REDACTED}", text)
    text = _BEARER_RE.sub(lambda m: f"{m.group(1)} {_REDACTED}", text)
    return text


class SecretRedactionFilter(logging.Filter):
    """Logging filter that redacts key=/token-shaped values from records.

    Attached to the root logger so every handler (stdout on Cloud Run included)
    sees scrubbed text, regardless of what the caller passed in.
    """

    def filter(self, record):
        try:
            msg = record.getMessage()
        except Exception:
            msg = str(record.msg)
        redacted = redact_secrets(msg)
        if redacted != msg:
            record.msg = redacted
            record.args = ()

        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a
                    for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: (redact_secrets(v) if isinstance(v, str) else v)
                    for k, v in record.args.items()
                }

        return True
