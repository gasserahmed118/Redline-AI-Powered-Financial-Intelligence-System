from decimal import Decimal
from app.schemas.core import NumericEvidenceState
class XbrlMatcher:
    def match_fact(self, facts:dict, concept:str, unit:str, period:str, value:Decimal|float|int|None=None)->dict:
        units=facts.get("facts",{}).get("us-gaap",{}).get(concept,{}).get("units",{})
        candidates=units.get(unit,[])
        for fact in candidates:
            if fact.get("fy") == period or fact.get("end") == period or fact.get("frame") == period:
                if value is None or abs(Decimal(str(fact.get("val")))-Decimal(str(value))) <= Decimal("1"):
                    return {"state":NumericEvidenceState.xbrl_verified,"fact":fact}
                return {"state":NumericEvidenceState.conflicting,"fact":fact}
        return {"state":NumericEvidenceState.unverified,"fact":None}
