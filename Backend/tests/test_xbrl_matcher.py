from decimal import Decimal
from app.schemas.core import NumericEvidenceState
from app.services.xbrl import XbrlMatcher
def test_xbrl_matcher_verifies_value():
    facts={"facts":{"us-gaap":{"Revenue":{"units":{"USD":[{"fy":"2024","val":100}]}}}}}
    assert XbrlMatcher().match_fact(facts,"Revenue","USD","2024",Decimal("100"))["state"] == NumericEvidenceState.xbrl_verified
