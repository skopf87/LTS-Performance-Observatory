"""Benchmark original Mathlib metadata compaction on a local Git fixture."""
import json, pathlib, tempfile, subprocess, time, sys, os
from .lean_gates import fetch,run
from .actual_preflight import PIN,ROOT
from .benchmarks import summarize

def checked(p,args):
    r=run(p,args)
    if r['rc']:raise RuntimeError(str(r))
    return r['stdout']
def main():
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);fetch(p,'.github/workflows/warm-lean-cache.yml')
        checked(p,['git','init','-q'])
        checked(p,['git','apply',str(ROOT/'benchmarks/patches/329372.diff')])
        text=(p/'.github/workflows/warm-lean-cache.yml').read_text()
        start=text.index('          mathlib="$OMA_FC/.lake/packages/mathlib"')
        end=text.index('          du -sh "$ELAN_HOME"',start)
        body='\n'.join(x[10:] for x in text[start:end].splitlines())
        origin=p/'origin';origin.mkdir();checked(origin,['git','init','-q','-b','main'])
        # Deterministic varied historical content; current source remains identical.
        import random,hashlib
        rng=random.Random(329372);stream=[]
        for i in range(1,501):
            data=rng.randbytes(32768)
            stream.append(f'commit refs/heads/main\nmark :{i}\ncommitter Fixture <f@x> {1700000000+i} +0000\ndata 1\nx\n'.encode())
            if i>1:stream.append(f'from :{i-1}\n'.encode())
            stream.append(f'M 100644 inline Source.lean\ndata {len(data)}\n'.encode()+data+b'\n\n')
        stream.append(b'done\n')
        subprocess.run(['git','fast-import','--quiet'],cwd=origin,input=b''.join(stream),check=True,capture_output=True,timeout=60)
        rows=[]
        for i in range(3):
            fc=p/f'fc{i}';m=fc/'.lake/packages/mathlib';m.parent.mkdir(parents=True)
            checked(p,['git','clone','-q','--no-local',origin.as_uri(),str(m)])
            before=checked(m,['git','rev-parse','HEAD']);digest=hashlib.sha256((m/'Source.lean').read_bytes()).hexdigest()
            (m/'.lake/build').mkdir(parents=True);(m/'.lake/build/sentinel').write_text('built fixture')
            def size():return sum(x.stat().st_size for x in (m/'.git').rglob('*') if x.is_file())
            full=size()
            script=p/'compact.sh';script.write_text('set -euo pipefail\nOMA_FC=$1\nready(){ git -C "$OMA_FC/.lake/packages/mathlib" rev-parse HEAD >/dev/null && test -f "$OMA_FC/.lake/packages/mathlib/.lake/build/sentinel"; }\n'+body+'\n')
            t=time.perf_counter();checked(p,['bash',str(script),str(fc)]);elapsed=time.perf_counter()-t
            after=size()
            if checked(m,['git','rev-parse','HEAD'])!=before or hashlib.sha256((m/'Source.lean').read_bytes()).hexdigest()!=digest or (m/'.lake/build/sentinel').read_text()!='built fixture':raise RuntimeError('source or build mismatch')
            if checked(m,['git','rev-parse','--is-shallow-repository']).strip()!='true':raise RuntimeError('compaction not applied')
            rows.append({'full_git_bytes':full,'shallow_git_bytes':after,'compaction_s':elapsed})
        report={'pr':329372,'baseline':PIN,'evidence':'actual_extracted_cache_code_synthetic_git','rows':rows,'size_comparison':summarize([(r['full_git_bytes'],r['shallow_git_bytes']) for r in rows]),'limitations':'Synthetic 500-commit repository; ready() mocked by Git revision and build sentinel; no real Mathlib or Lake cache restore.'}
        out=ROOT/'benchmarks/lean-cache-fixture.json';out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
if __name__=='__main__':main()
