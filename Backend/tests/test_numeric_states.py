from decimal import Decimal

from app.schemas.core import NumericEvidenceState
from app.services.xbrl import XbrlMatcher


def test_xbrl_matcher_reports_verified_conflicting_and_unverified_states():
    facts = {
        "facts": {
            "us-gaap": {
                "Revenue": {
                    "units": {
                        "USD": [
                            {"fy": "2024", "val": 100},
                            {"fy": "2023", "val": 90},
                        ]
                    }
                }
            }
        }
    }
    matcher = XbrlMatcher()

    verified = matcher.match_fact(facts, "Revenue", "USD", "2024", Decimal("100"))
    conflicting = matcher.match_fact(facts, "Revenue", "USD", "2024", Decimal("110"))
    unverified = matcher.match_fact(facts, "Revenue", "USD", "2022", Decimal("100"))

    assert verified["state"] == NumericEvidenceState.xbrl_verified
    assert conflicting["state"] == NumericEvidenceState.conflicting
    assert unverified["state"] == NumericEvidenceState.unverified


def test_numeric_evidence_state_includes_source_supported():
    assert NumericEvidenceState.source_supported.value == "source_supported"
