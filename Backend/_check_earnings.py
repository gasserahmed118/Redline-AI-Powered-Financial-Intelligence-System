import json
from pathlib import Path

b = json.loads(Path("data/pdf_compare/aapl_earnings_briefing.json").read_text())
for key in b:
    val = json.dumps(b[key]).lower()
    if "item 1a" in val:
        print(f"Found in key: {key}")
        if isinstance(b[key], str):
            idx = val.find("item 1a")
            print(f"  context: ...{val[max(0, idx - 80):idx + 80]}...")
        elif isinstance(b[key], list):
            for i, item in enumerate(b[key]):
                s = json.dumps(item).lower()
                if "item 1a" in s:
                    idx = s.find("item 1a")
                    print(f"  item {i}: ...{s[max(0, idx - 80):idx + 80]}...")
        elif isinstance(b[key], dict):
            s = json.dumps(b[key]).lower()
            idx = s.find("item 1a")
            print(f"  dict: ...{s[max(0, idx - 80):idx + 80]}...")
