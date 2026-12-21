with open('app/workflow/orchestrator.py', 'r') as f:
    content = f.read()

old = '''    async def resolve_conflicts(
        self,
        approval_id: str,
        note: str,
        actor: str = "reviewer",
    ) -> dict[str, Any]:
        approval = await store.get_approval(approval_id)'''

new = '''    async def resolve_conflicts(
        self,
        approval_id: str,
        note: str,
        actor: str = "reviewer",
    ) -> dict[str, Any]:
        approval = await store.get_approval(approval_id)'''

content = content.replace(old, new)

with open('app/workflow/orchestrator.py', 'w') as f:
    f.write(content)

print('Replaced')