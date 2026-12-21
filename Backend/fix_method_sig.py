with open('app/workflow/orchestrator.py', 'r') as f:
    content = f.read()

old_sig = 'async def resolve_conflicts(self, approval_id: str, note: str, actor: str = "reviewer") -> dict[str, Any]:'
new_sig = '''async def resolve_conflicts(
        self,
        approval_id: str,
        note: str,
        actor: str = "reviewer",
    ) -> dict[str, Any]:'''

content = content.replace(old_sig, new_sig)

with open('app/workflow/orchestrator.py', 'w') as f:
    f.write(content)

print('Fixed')