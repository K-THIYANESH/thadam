import json
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'data'/'synthetic'
a=json.loads((root/'accounts.json').read_text());p=json.loads((root/'posts.json').read_text());s=json.loads((root/'scenarios.json').read_text())
assert len(a)>=40 and len(p)>=150 and len(s)==10
ids={x['id'] for x in a}; postids={x['id'] for x in p}
assert all(x['account_id'] in ids for x in p)
assert all(x['parent_post_id'] is None or x['parent_post_id'] in postids for x in p)
assert len({x['scenario_id'] for x in p})==10
print({'accounts':len(a),'posts':len(p),'scenarios':len(s),'validation':'PASS'})
