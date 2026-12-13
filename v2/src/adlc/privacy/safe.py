"""The one door to a model: everything that came from outside goes through safe_for_model."""

import json
from typing import Any

from adlc.privacy.defang import defang
from adlc.privacy.redact import redact_data


def safe_for_model(data: Any, nonce: str | None = None) -> str:
    """Redact every string inside `data`, then wrap the result as untrusted text.

    A plain string stays text. Anything else (a tool result, an evidence pack) becomes JSON
    text. Order matters: redact first, so personal data never even reaches the tag step.
    Types that cannot be redacted raise TypeError (see redact_data).
    """
    clean = redact_data(data)
    text = clean if isinstance(clean, str) else json.dumps(clean, indent=2, ensure_ascii=False)
    return defang(text, nonce)
