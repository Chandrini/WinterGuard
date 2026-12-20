"""Supply 4 GitHub usernames in M1, M2, M3, M4 order."""
from pathlib import Path
import re
import sys
users = [x.removeprefix('@') for x in sys.argv[1:]]
if len(set(x.lower() for x in users)) != 4 or len(users) != 4 or any(
    not re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9-]{0,38}',x) for x in users):
    sys.exit('Usage: python tools/owners.py NETWORK THERMAL CLOUD WEB (four distinct usernames)')
a,b,c,d = ['@'+x for x in users]
out = Path(__file__).resolve().parents[1]/'.github'/'CODEOWNERS'
with out.open('x',encoding='utf-8') as f:
    f.write(f"""# Last match wins. GitHub accepts any ONE listed owner per matched path.
* {c} {a}
/physics/network/ {a} {b}
/physics/thermal/ {b} {a}
/simulation/ {b} {a}
/backend/ {c} {d}
/infra/ {c} {a}
/web/ {d} {c}
/contracts/ {a} {c}
/tests/ {b} {d}
/docs/ {d} {c}
/tools/ {a} {c}
/.github/ {c} {a}
/AGENTS.md {c} {a}
/CLAUDE.md {c} {a}
/CONSTRAINTS.md {c} {a}
""")
print('Review',out,'and verify all four have write access before enabling required reviews.')
