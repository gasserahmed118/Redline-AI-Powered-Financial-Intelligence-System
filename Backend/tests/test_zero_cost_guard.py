from app.agents.model_router import is_zero_cost_model


def test_prompt_pricing_microcharge_is_rejected():
    model = {
        "id": "vendor/almost-free:free",
        "pricing": {
            "prompt": "0.000001",
            "completion": "0",
            "request": "0",
            "image": "0",
            "web_search": "0",
        },
    }

    assert not is_zero_cost_model(model)
