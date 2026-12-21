class StepBoundaryRunner:
    def __init__(self):
        self.completed_steps: set[str] = set()
        self.side_effect_count = 0

    def run_step(self, step: str, *, has_side_effect: bool = False) -> str:
        if step in self.completed_steps:
            return "skipped"

        if has_side_effect:
            self.side_effect_count += 1
        self.completed_steps.add(step)
        return "completed"


def test_step_boundary_resume_does_not_duplicate_side_effects():
    runner = StepBoundaryRunner()

    assert runner.run_step("render_report") == "completed"
    assert runner.run_step("enqueue_action", has_side_effect=True) == "completed"

    resumed = StepBoundaryRunner()
    resumed.completed_steps = set(runner.completed_steps)
    resumed.side_effect_count = runner.side_effect_count

    assert resumed.run_step("enqueue_action", has_side_effect=True) == "skipped"
    assert resumed.run_step("approval") == "completed"
    assert resumed.side_effect_count == 1
