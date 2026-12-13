from __future__ import annotations
import argparse,json,sys
from pathlib import Path
MAX_BYTES=2_000_000

def load(path):
 raw=Path(path).read_bytes()
 if len(raw)>MAX_BYTES:raise ValueError(f"{path}: exceeds 2 MB")
 def pairs(items):
  d={}
  for k,v in items:
   if k in d:raise ValueError(f"duplicate JSON key: {k}")
   d[k]=v
  return d
 value=json.loads(raw.decode("utf-8","strict"),object_pairs_hook=pairs,parse_constant=lambda x:(_ for _ in ()).throw(ValueError(f"invalid number: {x}")))
 if not isinstance(value,dict):raise ValueError(f"{path}: expected object")
 return value

def verify(inventory,baseline):
 packages=inventory.get("packages");expected=baseline.get("expectations")
 if not isinstance(packages,list) or not isinstance(expected,list):raise ValueError("packages and expectations must be arrays")
 installed={}
 for i,p in enumerate(packages):
  if not isinstance(p,dict) or not all(isinstance(p.get(k),str) and p[k] for k in ("name","version","ecosystem")):raise ValueError(f"packages[{i}] requires name/version/ecosystem")
  installed.setdefault((p["ecosystem"],p["name"]),set()).add(p["version"])
 results=[]
 for i,e in enumerate(expected):
  if not isinstance(e,dict) or not all(isinstance(e.get(k),str) and e[k] for k in ("name","ecosystem","expected_version")):raise ValueError(f"expectations[{i}] malformed")
  observed=sorted(installed.get((e["ecosystem"],e["name"]),set()))
  status="inconclusive" if not observed else ("matches_expected" if e["expected_version"] in observed else "differs_from_expected")
  results.append({"name":e["name"],"ecosystem":e["ecosystem"],"expected_version":e["expected_version"],"observed_versions":observed,"status":status,"comparison":"exact_string","limitations":["Vendor backports and distro version semantics are not evaluated.","No running-process or configuration verification is performed."]})
 return {"schema_version":"1.0","mode":"offline_inventory_verification","system_mutation":False,"results":results}

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--inventory",required=True);p.add_argument("--baseline",required=True);p.add_argument("--out");a=p.parse_args()
 try:
  s=json.dumps(verify(load(a.inventory),load(a.baseline)),indent=2,sort_keys=True)+"\\n"
  if a.out:Path(a.out).write_text(s,encoding="utf-8")
  else:print(s,end="")
  return 0
 except (OSError,ValueError,json.JSONDecodeError) as e:print(f"patch-verify: refused: {e}",file=sys.stderr);return 2
if __name__=="__main__":raise SystemExit(main())
