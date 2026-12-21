"""Discover currently available zero-cost OpenRouter models for PLAN_A–E.

Usage:
  python -m scripts.resolve_free_model_plan
  python -m scripts.resolve_free_model_plan --write-plan

Never prints API keys. --write-plan updates only OPENROUTER_MODEL_PLAN_A–E lines.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agents.model_router import (  # noqa: E402
    FREE_MODEL_ALIAS,
    ModelRouter,
    is_zero_cost_model,
    prefer_text_models,
    supports_tools_and_structured,
)
from app.config import get_settings  # noqa: E402


def select_five(models: list[dict]) -> list[str]:
    candidates = prefer_text_models([m for m in models if is_zero_cost_model(m)])
    # Prefer explicit :free model IDs for the five primary slots
    free_suffix = [m for m in candidates if str(m.get("id") or "").endswith(":free")]
    structured = [m for m in free_suffix if supports_tools_and_structured(m)]
    pool = structured or free_suffix or [
        m for m in candidates if supports_tools_and_structured(m)
    ] or candidates
    pool = sorted(pool, key=lambda m: int(m.get("context_length") or 0), reverse=True)
    chosen: list[str] = []
    for model in pool:
        mid = str(model.get("id") or "")
        if not mid or mid == FREE_MODEL_ALIAS:
            continue
        if mid in chosen:
            continue
        chosen.append(mid)
        if len(chosen) == 5:
            break
    while len(chosen) < 5:
        for model in candidates:
            mid = str(model.get("id") or "")
            if mid and mid not in chosen and mid != FREE_MODEL_ALIAS:
                chosen.append(mid)
            if len(chosen) == 5:
                break
        break
    while len(chosen) < 5:
        chosen.append(FREE_MODEL_ALIAS)
        break
    return chosen[:5]


def write_plan(env_path: Path, plan: list[str]) -> None:
    text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    lines = text.splitlines()
    mapping = {
        "OPENROUTER_MODEL_PLAN_A": plan[0] if len(plan) > 0 else "",
        "OPENROUTER_MODEL_PLAN_B": plan[1] if len(plan) > 1 else "",
        "OPENROUTER_MODEL_PLAN_C": plan[2] if len(plan) > 2 else "",
        "OPENROUTER_MODEL_PLAN_D": plan[3] if len(plan) > 3 else "",
        "OPENROUTER_MODEL_PLAN_E": plan[4] if len(plan) > 4 else "",
    }
    seen = set()
    out: list[str] = []
    for line in lines:
        m = re.match(r"^([A-Z0-9_]+)=(.*)$", line)
        if m and m.group(1) in mapping:
            key = m.group(1)
            out.append(f"{key}={mapping[key]}")
            seen.add(key)
        else:
            out.append(line)
    for key, value in mapping.items():
        if key not in seen:
            out.append(f"{key}={value}")
    env_path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve five free OpenRouter model slots")
    parser.add_argument("--write-plan", action="store_true", help="Update only PLAN_A–E in .env")
    parser.add_argument("--env-file", default=str(Path.cwd().parent / ".env" if (Path.cwd().name == "backend") else Path.cwd() / ".env"))
    args = parser.parse_args()

    settings = get_settings()
    if not settings.openrouter_api_key:
        print("OPENROUTER_API_KEY is not configured. Cannot pin a live plan.")
        print("Public catalog probe will still list currently free :free models.")
    router = ModelRouter(settings)
    try:
        models = __import__("asyncio").run(router.probe_openrouter())
    except Exception as exc:
        print(f"Failed to query OpenRouter models: {exc.__class__.__name__}")
        return 1

    plan = select_five(models)
    labels = ["A", "B", "C", "D", "E"]
    print("# Recommended zero-cost OpenRouter plan (do not commit secrets)")
    for label, model_id in zip(labels, plan, strict=False):
        print(f"OPENROUTER_MODEL_PLAN_{label}={model_id}")
    if len(plan) < 5:
        print(f"# warning: only {len(plan)} suitable free models found")
    print(f"# optional final alias: OPENROUTER_FREE_ALIAS={FREE_MODEL_ALIAS}")

    if args.write_plan:
        env_path = Path(args.env_file)
        # Prefer repo-root .env
        candidates = [
            env_path,
            Path.cwd() / ".env",
            Path.cwd().parent / ".env",
            ROOT.parent / ".env",
        ]
        target = next((p for p in candidates if p.exists()), candidates[-1])
        write_plan(target, plan)
        print(f"# wrote PLAN_A–E to {target} (secrets preserved)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
