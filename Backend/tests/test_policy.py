from app.security.policy import PolicyDecision, PolicyEngine
def test_policy_fail_closed_unknown():
    assert PolicyEngine().decide_action("wire",{}).decision == PolicyDecision.deny
def test_policy_requires_approval_by_default():
    assert PolicyEngine().decide_action("report",{}).decision == PolicyDecision.require_approval
def test_policy_demo_allows_safe_action():
    assert PolicyEngine().decide_action("report",{},demo_mode=True).decision == PolicyDecision.allow
