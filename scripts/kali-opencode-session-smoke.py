"""Session-directory smoke test only; NOT a file-read security proof."""
import json, os, tempfile, urllib.parse, urllib.request, urllib.error
from pathlib import Path
base=os.environ.get("OPENCODE_URL","http://127.0.0.1:4096").rstrip("/")
def call(method,path,payload=None):
 data=json.dumps(payload).encode() if payload is not None else None
 req=urllib.request.Request(base+path,data=data,method=method,headers={"Content-Type":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=20) as r:
   raw=r.read(); return json.loads(raw) if raw else None
 except urllib.error.HTTPError as e:
  raise RuntimeError(f"{method} {path}: HTTP {e.code}: {e.read().decode(errors='replace')}") from e
health=call("GET","/global/health")
with tempfile.TemporaryDirectory(prefix="uat-alpha-beta-") as temp:
 roots=[Path(temp)/"alpha",Path(temp)/"beta"]
 for root in roots:
  root.mkdir(); (root/"marker.txt").write_text(root.name)
 ids=[]
 for root in roots:
  q=urllib.parse.urlencode({"directory":str(root)})
  result=call("POST","/session?"+q,{"title":"Kali staging "+root.name})
  sid=result.get("id") if isinstance(result,dict) else None
  if not sid: raise SystemExit("Session creation failed: "+repr(result))
  ids.append(sid)
 if ids[0]==ids[1]: raise SystemExit("Session IDs unexpectedly equal")
 for i,root in enumerate(roots):
  listing=call("GET","/session?"+urllib.parse.urlencode({"directory":str(root)}))
  visible={x.get("id") for x in listing if isinstance(x,dict)}
  if ids[i] not in visible or ids[1-i] in visible: raise SystemExit("Session isolation failed for "+str(root))
print(json.dumps({"session_directory_isolation":"PASS","real_file_read_isolation":"NOT_TESTED","note":"Session scoping only; not OpenCode read-tool denial."},indent=2))
