"""Static patch applicability against pinned upstream files; never execute upstream."""
import json, pathlib, subprocess, tempfile, hashlib, urllib.request, re
PIN='5ba4fba9a1fb1114bb0c3d78f2c9ddc8853343e5'
ROOT=pathlib.Path(__file__).resolve().parents[1]
ALLOW={311061:['tools/batch_check.sh'],407911:['tools/site_batch.sh','tests/test_site_batch.sh'],401590:['tools/batch_lib.sh','tests/test_batch_group_rebase.sh']}
def check(pr):
    patch=ROOT/'benchmarks'/'patches'/f'{pr}.diff'
    data=patch.read_bytes()
    paths=re.findall(rb'^diff --git a/(\S+) b/(\S+)$',data,re.M)
    if sorted(x.decode() for x,y in paths if x==y)!=sorted(ALLOW[pr]) or len(paths)!=len(ALLOW[pr]):raise ValueError('unexpected paths')
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        hashes={}
        for path in ALLOW[pr]:
            url=f'https://raw.githubusercontent.com/lefttosolve2/open-math-agents/{PIN}/{path}'
            with urllib.request.urlopen(url,timeout=30) as r:raw=r.read(8_000_001)
            if len(raw)>8_000_000:raise ValueError('file cap')
            target=root/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
            hashes[path]=hashlib.sha256(raw).hexdigest()
        def run(*args):
            return subprocess.run(['git',*args],cwd=d,capture_output=True,text=True,timeout=30)
        run('init','-q').check_returncode()
        for path in ALLOW[pr]:
            if path.startswith('tools/'): (root/path).chmod(0o755)
        result=run('apply','--check',str(patch))
        row={'pr':pr,'baseline':PIN,'patch_sha256':hashlib.sha256(data).hexdigest(),'baseline_file_sha256':hashes,'apply_check':result.returncode==0,'stderr':result.stderr,'evidence':'static_applicability_only'}
        if result.returncode==0:
            run('apply',str(patch)).check_returncode()
            row['syntax']={}
            for path in ALLOW[pr]:
                r=subprocess.run(['bash','-n',str(root/path)],capture_output=True,text=True,timeout=30)
                row['syntax'][path]={'ok':r.returncode==0,'stderr':r.stderr}
        return row
if __name__=='__main__':
    rows=[check(pr) for pr in ALLOW]
    out=ROOT/'benchmarks'/'actual-preflight.json';out.write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(rows,indent=2))
    if any(not r['apply_check'] or not all(v['ok'] for v in r.get('syntax',{}).values()) for r in rows):raise SystemExit(1)
