with open('app/workflow/orchestrator.py', 'rb') as f:
    content = f.read()
idx = content.find(b'async def resolve_conflicts')
if idx >= 0:
    context = content[idx-100:idx+200]
    for i, b in enumerate(context):
        if b in (9, 10, 13, 32):
            ch = chr(b) if 32 <= b < 127 else 'CTRL'
            print(idx-50+i, b, ch)