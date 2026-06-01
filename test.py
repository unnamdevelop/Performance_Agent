import os
from pathlib import Path

# Load .env manually
with open('.env') as f:
    for line in f:
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, _, v = line.partition('=')
            os.environ[k.strip()] = v.strip()

key = os.environ.get('OPENAI_API_KEY', '')
jmx = os.environ.get('JMETER_BIN', '')
print('OPENAI_API_KEY:', key + '...' if key else 'MISSING')
print('JMETER_BIN    :', jmx if jmx else 'MISSING')
print('JMETER exists :', Path(jmx).exists() if jmx else False)