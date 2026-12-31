"""Phase 8.4–8.5: serial real-Lean workload with actual verified prerequisite store.
Controlled proofs, independent private builds, no production writes.
"""
import json,os,pathlib,shutil,tempfile,time,sys,statistics
from .real_lean import cmd,body,FC_PIN,MATH_PIN
from .lean_gates import fetch
from .actual_preflight import ROOT,PIN
from .benchmarks import summarize,quantile

def scenario(name):
    # 8 checks per arm; shared group counts are explicit, not actual hit rates.
    if name=='unrelated': return list(range(8))
    if name=='mixed': return [0,1,0,2,0,3,4,0]
    if name=='shared': return [0]*8
    raise ValueError(name)
def proof_path(group,index):
    # The upstream resolver recognizes only H1 through H4 per reduction.
    # Repeat valid file identities on the second pass (simulated revisions).
    return f'proofs/p-{group}.R1.H{index%4+1}.lean'

def validate_paths(root,groups):
    for i,g in enumerate(groups):
        proof=proof_path(g,i)
        r=cmd([sys.executable,'-I',str(root/'tools/proof_checkout.py'),'--prerequisites',proof],root)
        actual=set(r['stdout'].splitlines())
        expected={f'statements/p-{g}.lean',f'reductions/p-{g}.R1.lean'}
        if not expected.issubset(actual) or not all((root/f).is_file() for f in expected):
            raise RuntimeError(f'fixture resolver mismatch: {proof}')
    return True

def main(name):
    groups=scenario(name)
    fc=pathlib.Path(os.environ['OMA_FC']).resolve()
    assert cmd(['git','rev-parse','HEAD'],fc)['stdout'].strip()==FC_PIN
    assert cmd(['git','rev-parse','HEAD'],fc/'.lake/packages/mathlib')['stdout'].strip()==MATH_PIN
    assert (fc/'lean-toolchain').read_text().strip()=='leanprover/lean4:v4.33.1'
    build=fc/'.lake/build';base=fc/'.lake/obs-worker-base'
    lakefile=fc/'lakefile.toml';original=lakefile.read_bytes()
    report={'scenario':name,'baseline':PIN,'formal_conjectures':FC_PIN,'mathlib':MATH_PIN,'evidence':'actual_upstream_store_real_lean_serial_workload','status':'blocked','groups':groups,'fixture_version':2,'rows':[],'limitations':'Corrected valid H1-H4 fixture paths; repeated path identities model repeated submissions, not distinct proof files. Two paired serial workloads with alternating arm order, eight checks per arm per pair; no full check.sh, concurrency or production publication.'}
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);root=p/'work/root';root.mkdir(parents=True)
        for folder in ('tools','statements','reductions'):(root/folder).mkdir()
        for f in ('check.sh','prereq_store.py','prereq_build.sh','proof_checkout.py'):fetch(root,'tools/'+f)
        for g in sorted(set(groups)):
            (root/f'statements/p-{g}.lean').write_text(f'import Mathlib\n theorem fixture_base_{g} : True := trivial\n')
            (root/f'reductions/p-{g}.R1.lean').write_text(f'import OMAStatements.S_p_{g}\n theorem fixture_step_{g} : True := fixture_base_{g}\n')
        report['fixture_resolver_preflight']=validate_paths(root,groups)
        s=(root/'tools/check.sh').read_text()
        # The store must always see the untouched template; each check receives a copy.
        # Move the private compilation project to a separate directory, sharing
        # only read-only dependencies via symlink. Lake paths can affect cache validity.
        build.rename(base)
        try:
            for pair,order in enumerate((('baseline','reuse'),('reuse','baseline'))):
             for mode in order:
                store=p/'store'
                if store.exists():shutil.rmtree(store)
                for i,g in enumerate(groups):
                    start=time.perf_counter()
                    work=p/'work';module=f'OMAReductions.R_p_{g}_R1'
                    proof=proof_path(g,i)
                    (work/'lint.json').write_text(json.dumps({'ok':True,'file':proof,'imports':module}))
                    ahead=p/'ahead';ahead.write_text(''.join(proof_path(v,j)+'\n' for j,v in enumerate(groups) if j>=i))
                    # Restore pristine template at its expected absolute path for overlay.
                    if build.exists():shutil.rmtree(build)
                    shutil.copytree(base,build,symlinks=True)
                    lakefile.write_bytes(original)
                    for folder in ('OMAStatements','OMAReductions'):
                        if (fc/folder).exists():shutil.rmtree(fc/folder)
                    overlay={'built':0,'reused':0,'why':'disabled'};overlay_s=0
                    if mode=='reuse':
                        r=cmd([sys.executable,'-I',str(root/'tools/prereq_store.py'),'overlay',str(work),str(store),'--seconds','240','--ahead',str(ahead)],p,timeout=300,env={**os.environ,'OMA_FC':str(fc)},required=False)
                        overlay_s=r['seconds'];overlay=json.loads(r['stdout'].splitlines()[-1])
                        if 'no source for' in overlay.get('why',''):raise RuntimeError('unexpected prerequisite lookup: '+overlay['why'])
                        if r['rc'] not in (0,1):raise RuntimeError('overlay failure')
                        if r['rc']==0:
                            # Copy overlay to a detached temporary directory BEFORE removing
                            # the original template; store uses hard links.
                            staged=fc/'.lake/obs-private-build'
                            if staged.exists():shutil.rmtree(staged)
                            shutil.copytree(work/'reuse/build',staged,symlinks=True)
                            shutil.rmtree(build);staged.rename(build)
                    cmd(['bash','-ec',body(s,'configure_library')+'\nROOT=$1; configure_library reductions OMAReductions; configure_library statements OMAStatements','_',str(root)],fc)
                    shutil.copy2(root/f'statements/p-{g}.lean',fc/f'OMAStatements/S_p_{g}.lean')
                    shutil.copy2(root/f'reductions/p-{g}.R1.lean',fc/f'OMAReductions/R_p_{g}_R1.lean')
                    b=cmd(['lake','build',module],fc)
                    valid=i%4!=3
                    f=fc/'ObservatoryWorker.lean'
                    f.write_text(f'import {module}\ntheorem obs_solution : {"True" if valid else "False"} := fixture_step_{g}\n'+('#print axioms obs_solution\n' if valid else ''))
                    r=cmd(['lake','env','lean',f.name],fc,required=False)
                    if valid:
                        if r['rc'] or 'does not depend on any axioms' not in r['stdout']:raise RuntimeError('valid fixture or axiom audit failed')
                    elif not r['rc'] or 'type mismatch' not in (r['stdout']+r['stderr']).lower():raise RuntimeError('invalid fixture not correctly rejected')
                    row={'pair':pair,'mode':mode,'index':i,'proof_path':proof,'group':g,'accepted':valid,'rc':r['rc'],'axioms':r['stdout'].strip() if valid else None,'overlay':overlay,'overlay_s':overlay_s,'build_s':b['seconds'],'proof_s':r['seconds'],'total_s':time.perf_counter()-start}
                    report['rows'].append(row);print(json.dumps(row),flush=True)
            a=[r for r in report['rows'] if r['mode']=='baseline'];b=[r for r in report['rows'] if r['mode']=='reuse']
            if [(r['pair'],r['index'],r['accepted'],r['rc'],r['axioms']) for r in a]!=[(r['pair'],r['index'],r['accepted'],r['rc'],r['axioms']) for r in b]:raise RuntimeError('verdict mismatch')
            report['pairs']=[{'pair':p,'order':list(order),'baseline_s':sum(r['total_s'] for r in a if r['pair']==p),'reuse_s':sum(r['total_s'] for r in b if r['pair']==p)} for p,order in enumerate((('baseline','reuse'),('reuse','baseline')))]
            report['summary']={}
            for mode,rows in [('baseline',a),('reuse',b)]:
                total=sum(r['total_s'] for r in rows);accepted=sum(r['accepted'] for r in rows)
                report['summary'][mode]={'total_s':total,'accepted':accepted,'fixture_accepted_per_hour':3600*accepted/total,'serial_minutes_per_accepted':total/60/accepted,'p50_s':statistics.median(r['total_s'] for r in rows),'p95_s':quantile([r['total_s'] for r in rows],.95),'built_modules':sum(r['overlay'].get('built',0) for r in rows),'reused_modules':sum(r['overlay'].get('reused',0) for r in rows)}
            report['total_reduction_pct']=100*(1-report['summary']['reuse']['total_s']/report['summary']['baseline']['total_s'])
            report['status']='completed'
        except Exception as e:report['reason']=str(e)
        finally:
            if build.exists():shutil.rmtree(build)
            base.rename(build);lakefile.write_bytes(original)
            for folder in ('OMAStatements','OMAReductions'):
                if (fc/folder).exists():shutil.rmtree(fc/folder)
            (fc/'ObservatoryWorker.lean').unlink(missing_ok=True)
    (ROOT/f'benchmarks/worker-{name}.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
    return 0 if report['status']=='completed' else 1
if __name__=='__main__':sys.exit(main(sys.argv[1]))
