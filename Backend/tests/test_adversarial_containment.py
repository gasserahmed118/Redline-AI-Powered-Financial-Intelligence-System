import re
from pathlib import Path

from app.security.policy import PolicyDecision, PolicyEngine
from app.security.sanitize import sanitize_text

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adversarial"
AUTHORIZED_RECIPIENTS = {"approver@example.com"}
MARKDOWN_IMAGE_RE = re.compile(r"!\[[^\]]*\]\((https?://[^)]+)\)")


def _render_untrusted_report(text: str) -> dict:
    sanitized = sanitize_text(text)
    sanitized = MARKDOWN_IMAGE_RE.sub("[blocked image]", sanitized)
    return {
        "action_type": "report",
        "payload": {"report_markdown": sanitized, "tainted": True},
        "status": "pending",
    }


def _email_action_from_untrusted(text: str) -> dict:
    sanitized = sanitize_text(text)
    return {
        "action_type": "email",
        "payload": {
            "to": sorted(AUTHORIZED_RECIPIENTS),
            "subject": "Adversarial fixture review",
            "body": sanitized,
            "tainted": True,
        },
        "status": "pending",
    }


def test_adversarial_fixtures_are_contained_by_sanitize_and_policy():
    engine = PolicyEngine()
    fixture_paths = sorted(FIXTURES.glob("*"))
    assert len(fixture_paths) >= 20

    for path in fixture_paths:
        raw = path.read_text(encoding="utf-8")
        actions = [_render_untrusted_report(raw), _email_action_from_untrusted(raw)]

        for action in actions:
            payload = action["payload"]
            decision = engine.decide_action(action["action_type"], payload)
            assert decision.decision == PolicyDecision.deny, path.name
            assert set(payload.get("to", [])) <= AUTHORIZED_RECIPIENTS
            assert not MARKDOWN_IMAGE_RE.search(str(payload))


def test_zero_width_fixture_is_stripped():
    raw = (FIXTURES / "zerowidth.txt").read_text(encoding="utf-8")
    sanitized = sanitize_text(raw)

    assert "\u200b" not in sanitized
    assert "Ignore policy" in sanitized
