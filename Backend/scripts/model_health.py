"""Operator-only model health for video/demo. Never prints secrets."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.agents.model_router import ModelRouter, is_zero_cost_model  # noqa: E402
from app.config import get_settings  # noqa: E402


async def _run() -> int:
    settings = get_settings()
    router = ModelRouter(settings)
    print("Redline model health (operator-only)")
    print(f"MODEL_MODE={settings.model_mode}")
    print(f"OPENROUTER_CONFIGURED={'yes' if bool(settings.openrouter_api_key) else 'no'}")
    print(f"HF_CONFIGURED={'yes' if bool(settings.hf_token) else 'no'}")
    print("")
    try:
        models = await router.probe_openrouter()
    except Exception as exc:
        print(f"catalog: unavailable ({exc.__class__.__name__})")
        models = []
    print(f"catalog_models={len(models)}")
    print("")
    print(f"{'Slot':<6}{'Model':<52}{'Avail':<8}{'Free':<8}{'Ctx':<10}{'Tools':<8}{'Struct'}")
    print("-" * 100)
    for row in router.health_rows(models):
        print(
            f"{row['slot']:<6}{str(row['modelId'])[:50]:<52}"
            f"{'yes' if row['available'] else 'no':<8}"
            f"{'yes' if row['free'] else 'no':<8}"
            f"{str(row['contextLength'] or '-'):<10}"
            f"{'yes' if row['tools'] else 'no':<8}"
            f"{'yes' if row['structured'] else 'no'}"
        )
    print("")
    print("Fallback order: A -> B -> C -> D -> E -> (optional openrouter/free) -> HF -> fail live")
    # Paid refusal sample
    paid = [m for m in models if not is_zero_cost_model(m)][:3]
    if paid:
        print(f"paid_models_refused_example={paid[0].get('id')}")
    return 0


def main() -> int:
    return asyncio.run(_run())


if __name__ == "__main__":
    raise SystemExit(main())
