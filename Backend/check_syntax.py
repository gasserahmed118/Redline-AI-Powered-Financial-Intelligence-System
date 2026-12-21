import ast
with open('app/workflow/orchestrator.py', 'r') as f:
    source = f.read()
try:
    ast.parse(source)
    print('Syntax OK')
except SyntaxError as e:
    print(f'Syntax error at line {e.lineno}, col {e.offset}: {e.msg}')
    print(f'  Text: {repr(e.text)}')
    with open('app/workflow/orchestrator.py', 'r') as f:
        lines = f.readlines()
    for i in range(max(0, e.lineno-3), min(len(lines), e.lineno+2)):
        print(f'{i+1}: {repr(lines[i])}')