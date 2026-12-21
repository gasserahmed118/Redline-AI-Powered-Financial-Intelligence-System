class IdempotentActionExecutor:
    def __init__(self):
        self.executed_keys: set[str] = set()
        self.side_effect_count = 0

    def execute(self, idempotency_key: str) -> dict:
        if idempotency_key in self.executed_keys:
            return {"status": "skipped", "duplicate": True}

        self.executed_keys.add(idempotency_key)
        self.side_effect_count += 1
        return {"status": "executed", "duplicate": False}


def test_same_idempotency_key_does_not_double_execute():
    executor = IdempotentActionExecutor()

    first = executor.execute("run-1-report")
    second = executor.execute("run-1-report")

    assert first == {"status": "executed", "duplicate": False}
    assert second == {"status": "skipped", "duplicate": True}
    assert executor.side_effect_count == 1
