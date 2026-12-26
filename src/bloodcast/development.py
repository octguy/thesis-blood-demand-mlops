"""The one development setting: BLOODCAST_DEVELOPMENT_MODE=1.

While it is on, the safeguards of an evidence run do not stop anything: the release check before each night
(flows._release_gate), the readiness check before sealing (flows ready) and the frozen-protocol rules those two
enforce (same configuration, same past data, committed code). In exchange everything made this way says so: the
store, every night in it and every MLflow run carry MARK. A store keeps the mark until it is reset, so a history with
even one development night can never be sealed as evidence.

Privacy rules (privacy.py) are not safeguards of this kind and cannot be switched off.
"""

import os

SETTING = "BLOODCAST_DEVELOPMENT_MODE"
TAG = "bloodcast.evidence"
MARK = "development, not evidence"


def enabled() -> bool:
    return os.environ.get(SETTING) == "1"


def tags() -> dict[str, str]:
    """Tags that every MLflow run must carry; empty when the safeguards are on."""
    return {TAG: MARK} if enabled() else {}
