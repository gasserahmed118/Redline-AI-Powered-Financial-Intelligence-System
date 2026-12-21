with open('app/workflow/orchestrator.py', 'r') as f:
    lines = f.readlines()

# Find the resolve_conflicts method and the following methods
# Replace from "async def resolve_conflicts(" to the next method

new_lines = []
in_resolve = False
skip_until_next_method = False

for i, line in enumerate(lines):
    if line.strip().startswith('async def resolve_conflicts('):
        in_resolve = True
        # Replace with properly formatted version
        new_lines.extend([
            '\n',
            '    async def resolve_conflicts(\n',
            '        self,\n',
            '        approval_id: str,\n',
            '        note: str,\n',
            '        actor: str = "reviewer",\n',
            '    ) -> dict[str, Any]:\n',
            '        approval = await store.get_approval(approval_id)\n',
            '        if not approval:\n',
            '            raise KeyError(approval_id)\n',
            '        updated = await store.update_approval(\n',
            '            approval_id,\n',
            '            conflictsResolved=True,\n',
            '            conflictResolutionNote=note,\n',
            '            conflictResolvedBy=actor,\n',
            '            conflictResolvedAt=_now(),\n',
            '        )\n',
            '        run = await store.get_run(approval.get("runId", "")) or {}\n',
            '        # Clear conflicts on the run since they\'ve been resolved\n',
            '        if run.get("conflicts", 0) > 0:\n',
            '            await store.update_run(approval.get("runId", ""), conflicts=0)\n',
            '        await store.add_activity(\n',
            '            {\n',
            '                "id": f"act-{uuid4().hex[:8]}",\n',
            '                "action": "conflicts_resolved",\n',
            '                "actionType": "conflicts_resolved",\n',
            '                "status": "prepared",\n',
            '                "actor": actor,\n',
            '                "timestamp": _now(),\n',
            '                "bytesHash": "",\n',
            '                "runId": approval.get("runId"),\n',
            '                "runName": run.get("name"),\n',
            '                "companies": run.get("companies", []),\n',
            '                "subject": "Conflicts resolved",\n',
            '                "outcome": "Reviewer marked conflicts resolved",\n',
            '                "delivered": False,\n',
            '                "reason": note,\n',
            '            }\n',
            '        )\n',
            '        await self._write_approval_audit(approval, "conflicts_resolved", actor, approval.get("payload", {}), approval.get("renderedActionBytes", ""))\n',
            '        return updated or approval\n',
            '\n',
        ])
        skip_until_next_method = True
        continue
    
    if skip_until_next_method:
        # Skip until we hit the next method (line starting with "async def " or "def " at indent 4)
        stripped = line.strip()
        if stripped.startswith('async def ') or (stripped.startswith('def ') and not stripped.startswith('    def ')):
            # This is the next method
            skip_until_next_method = False
        else:
            continue
    
    if not in_resolve and not skip_until_next_method:
        new_lines.append(line)

with open('app/workflow/orchestrator.py', 'w') as f:
    f.writelines(new_lines)

print('Fixed resolve_conflicts method')