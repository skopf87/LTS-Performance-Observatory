"""Real pinned Lean + Formal Conjectures + Mathlib component benchmarks.

Only locally generated, trusted Lean fixtures. No production submissions.
"""
import json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, hashlib
from .lean_gates import fetch
from .actual_preflight import PIN,ROOT
from .benchmarks import summarize

FC_PIN='9097e2f90e66d2f6244209cb1c07f7120d17ec53'
MATH_PIN='0df444a360eaa60ab8c11dca51a86af692955474'
MODULE='OMAReductions.R_p_one_R1'
def cmd(args,cwd,timeout=600,env=None,required=True):
    t=time.perf_counter()
    r=subprocess.run(args,cwd=cwd,env=env,capture_output=True,text=True,timeout=timeout)
    row={'rc':r.returncode,'seconds':time.perf_counter()-t,'stdout':r.stdout[-8000:],'stderr':r.stderr[-8000:]}
    if required and r.returncode:raise RuntimeError(str(args)+': '+str(row))
    return row
def body(s,n):
    m=re.search(r'^'+re.escape(n)+r'\(\) \{.*?^\}',s,re.M|re.S)
    if not m:raise ValueError(n)
    return m.group(0)
def save(name,r):
    r.update(baseline=PIN,formal_conjectures=FC_PIN,mathlib=MATH_PIN)
    (ROOT/'benchmarks'/f'real-lean-{name}.json').write_text(json.dumps(r,indent=2)+'\n')
    print(json.dumps(r,indent=2),flush=True)
def source_fixture(p):
    for sub in ('tools','statements','reductions'): (p/sub).mkdir(parents=True,exist_ok=True)
    for f in ('check.sh','oma_stage.lean','prereq_store.py','prereq_build.sh','proof_checkout.py'):fetch(p,'tools/'+f)
    (p/'statements/p-one.lean').write_text('import Mathlib\n theorem fixture_base : True := trivial\n')
    (p/'reductions/p-one.R1.lean').write_text('import OMAStatements.S_p_one\n theorem fixture_step : True := fixture_base\n')
    for i in range(10000):
        (p/'statements'/f'unused-{i}.lean').write_text('import Mathlib\n-- unused fixture\n')
    return (p/'tools/check.sh').read_text()
def stage(p,fc,s,lean):
    rows=[]
    for i in range(5):
        times={}
        for mode in (('selective','full') if i%2==0 else ('full','selective')):
            dst=p/f'stage-{i}-{mode}';dst.mkdir()
            for n in ('OMAStatements','OMAReductions'):(dst/n).mkdir()
            if mode=='selective':
                r=cmd([lean,'--run',str(p/'tools/oma_stage.lean'),str(p),MODULE],dst)
            else:
                r=cmd(['bash','-ec',body(s,'copy_library')+'\nROOT=$1; copy_library reductions OMAReductions R_; copy_library statements OMAStatements S_', '_',str(p)],dst)
            for name in ('OMAStatements/S_p_one.lean','OMAReductions/R_p_one_R1.lean'):
                expected=p/('statements/p-one.lean' if name.startswith('OMAStatements') else 'reductions/p-one.R1.lean')
                if (dst/name).read_bytes()!=expected.read_bytes():raise RuntimeError('staging mismatch')
            times[mode]=r['seconds']
            times[mode+'_files']=len(list(dst.rglob('*.lean')))
            shutil.rmtree(dst)
        rows.append(times)
    save('staging',{'evidence':'actual_lean_parser_controlled_sources','rows':rows,'timings':summarize([(r['full'],r['selective']) for r in rows]),'correctness':'required source bytes equal; actual proof compilation measured separately'})
def reuse(p,fc,s):
    env={**os.environ,'OMA_FC':str(fc)}
    # Preserve the pinned project's base build and lakefile. Every trial starts
    # from a private copy; never write through hard-linked store artifacts.
    build=fc/'.lake/build';base=fc/'.lake/observatory-base'
    lakefile=fc/'lakefile.toml';original=lakefile.read_bytes()
    if base.exists():raise RuntimeError('unexpected base directory')
    rows=[];overlays=[]
    work=p/'work';(work/'root').mkdir(parents=True)
    for folder in ('tools','statements','reductions'):
        # Store only needs the declared prerequisite chain, not distractors.
        target=work/'root'/folder;target.mkdir()
        sources=list((p/folder).iterdir()) if folder=='tools' else [f for f in (p/folder).iterdir() if f.name.startswith('p-one')]
        for f in sources:shutil.copy2(f,target/f.name)
    (work/'lint.json').write_text(json.dumps({'ok':True,'file':'proofs/p-one.R1.H1.lean','imports':MODULE}))
    ahead=p/'ahead';ahead.write_text('proofs/p-one.R1.H1.lean\nproofs/p-one.R1.H2.lean\nproofs/p-one.R1.H3.lean\n')
    store=p/'store'
    # Build/replay actual upstream cache entries in its own bwrap sandbox.
    # No disabled sandbox fallback.
    for i in range(2):
        r=cmd([sys.executable,'-I',str(work/'root/tools/prereq_store.py'),'overlay',str(work),str(store),'--seconds','240','--ahead',str(ahead)],p,timeout=300,env=env,required=False)
        try:r['result']=json.loads(r['stdout'].splitlines()[-1])
        except (ValueError,IndexError):r['result']={}
        overlays.append(r)
        if r['rc']!=0 or not (work/'reuse/build').is_dir():
            save('reuse',{'evidence':'actual_upstream_store_attempt','status':'blocked','overlays':overlays,'reason':'sandbox, disk, build or replay did not yield a verified overlay'})
            return
    if not overlays[0]['result'].get('built') or not overlays[1]['result'].get('reused'):
        save('reuse',{'evidence':'actual_upstream_store_attempt','status':'blocked','overlays':overlays,'reason':'expected cold build and warm reuse not observed'})
        return
    build.rename(base)
    try:
        # Configure the same merged libraries as check.sh.
        cmd(['bash','-ec',body(s,'configure_library')+'\nROOT=$1; configure_library reductions OMAReductions; configure_library statements OMAStatements','_',str(p)],fc)
        for folder in ('OMAStatements','OMAReductions'):
            if not (fc/folder).is_dir():raise RuntimeError('library missing')
        shutil.copy2(p/'statements/p-one.lean',fc/'OMAStatements/S_p_one.lean')
        shutil.copy2(p/'reductions/p-one.R1.lean',fc/'OMAReductions/R_p_one_R1.lean')
        good=fc/'ObservatoryGood.lean';bad=fc/'ObservatoryBad.lean'
        good.write_text('import '+MODULE+'\ntheorem obs_solution : True := fixture_step\n#print axioms obs_solution\n')
        bad.write_text('import '+MODULE+'\ntheorem obs_bad : False := fixture_step\n')
        for i in range(3):
            result={}
            for mode in (('cold','warm') if i%2==0 else ('warm','cold')):
                if build.exists():shutil.rmtree(build)
                t=time.perf_counter()
                shutil.copytree(base if mode=='cold' else work/'reuse/build',build,symlinks=True)
                copy_s=time.perf_counter()-t
                b=cmd(['lake','build',MODULE],fc)
                g=cmd(['lake','env','lean',good.name],fc)
                f=cmd(['lake','env','lean',bad.name],fc,required=False)
                if f['rc']==0 or 'type mismatch' not in (f['stdout']+f['stderr']).lower():raise RuntimeError('invalid fixture not correctly rejected')
                if 'obs_solution' not in g['stdout']:raise RuntimeError('missing axiom report')
                result[mode]={'copy_s':copy_s,'build_s':b['seconds'],'proof_s':g['seconds'],'reject_s':f['seconds'],'axioms':g['stdout'].strip(),'reject_rc':f['rc']}
            if result['cold']['axioms']!=result['warm']['axioms']:raise RuntimeError('axiom report mismatch')
            rows.append(result)
        save('reuse',{'evidence':'actual_upstream_store_real_lean_controlled_fixture','status':'completed','overlays':overlays,'rows':rows,'build_timings':summarize([(r['cold']['build_s'],r['warm']['build_s']) for r in rows]),'limitations':'Direct Lake and Lean fixture checks, not full production check.sh verdict pipeline; warm overlay setup measured separately.'})
    finally:
        if build.exists():shutil.rmtree(build)
        base.rename(build);lakefile.write_bytes(original)
        for folder in ('OMAStatements','OMAReductions'):
            if (fc/folder).exists():shutil.rmtree(fc/folder)
        for name in ('ObservatoryGood.lean','ObservatoryBad.lean'):(fc/name).unlink(missing_ok=True)
def cache(p,fc):
    fetch(p,'.github/workflows/warm-lean-cache.yml')
    cmd(['git','init','-q'],p)
    cmd(['git','apply',str(ROOT/'benchmarks/patches/329372.diff')],p)
    text=(p/'.github/workflows/warm-lean-cache.yml').read_text()
    start=text.index('          mathlib="$OMA_FC/.lake/packages/mathlib"')
    end=text.index('          du -sh "$ELAN_HOME"',start)
    block='\n'.join(x[10:] for x in text[start:end].splitlines())
    m=fc/'.lake/packages/mathlib'
    def size():return sum(x.stat().st_size for x in (m/'.git').rglob('*') if x.is_file())
    def archive(label):
        dest=p/f'{label}.tar.zst'
        r=cmd(['bash','-o','pipefail','-c','tar -cf - -C "$1" .git | zstd -q -T2 -o "$2"','_',str(m),str(dest)],p,timeout=300)
        n=dest.stat().st_size
        t=time.perf_counter();restore=p/f'restore-{label}';restore.mkdir()
        cmd(['tar','--zstd','-xf',str(dest),'-C',str(restore)],p)
        duration=time.perf_counter()-t
        if cmd(['git','rev-parse','HEAD'],restore)['stdout'].strip()!=MATH_PIN:raise RuntimeError('restored revision mismatch')
        shutil.rmtree(restore);dest.unlink()
        return {'archive_bytes':n,'archive_s':r['seconds'],'restore_s':duration}
    ready=['lake','build','--no-build','FormalConjecturesUtil','FormalConjecturesForMathlib']
    cmd(ready,fc)
    before={'git_bytes':size(),'shallow':cmd(['git','rev-parse','--is-shallow-repository'],m)['stdout'].strip(),**archive('full')}
    script=p/'compact.sh';script.write_text('set -euo pipefail\nOMA_FC=$1\nready(){ (cd "$OMA_FC" && lake build --no-build FormalConjecturesUtil FormalConjecturesForMathlib); }\n'+block+'\n')
    r=cmd(['bash',str(script),str(fc)],p,timeout=600)
    cmd(ready,fc)
    if cmd(['git','rev-parse','HEAD'],m)['stdout'].strip()!=MATH_PIN:raise RuntimeError('mathlib revision mismatch')
    after={'git_bytes':size(),'shallow':cmd(['git','rev-parse','--is-shallow-repository'],m)['stdout'].strip(),**archive('compact')}
    save('cache',{'evidence':'actual_mathlib_git_metadata_and_lake_readiness','before':before,'after':after,'compaction':r,'git_reduction_pct':100*(1-after['git_bytes']/before['git_bytes']),'archive_reduction_pct':100*(1-after['archive_bytes']/before['archive_bytes']),'limitations':'One paired run, .git-only archives; not full cache archive or hosted cache service restore. May already be shallow.'})
def main():
    fc=pathlib.Path(os.environ['OMA_FC']).resolve()
    if cmd(['git','rev-parse','HEAD'],fc)['stdout'].strip()!=FC_PIN:raise RuntimeError('FC pin mismatch')
    if cmd(['git','rev-parse','HEAD'],fc/'.lake/packages/mathlib')['stdout'].strip()!=MATH_PIN:raise RuntimeError('Mathlib pin mismatch')
    if (fc/'lean-toolchain').read_text().strip()!='leanprover/lean4:v4.33.1':raise RuntimeError('toolchain mismatch')
    lean=cmd(['elan','which','lean'],fc)['stdout'].strip()
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);s=source_fixture(p)
        for name,fn in [('staging',lambda:stage(p,fc,s,lean)),('reuse',lambda:reuse(p,fc,s)),('cache',lambda:cache(p,fc))]:
            try:fn()
            except Exception as e:save(name,{'status':'blocked','reason':str(e)})
if __name__=='__main__':main()
