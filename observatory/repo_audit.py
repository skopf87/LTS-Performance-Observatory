"""Conservative pattern scan, reporting no matched values. Not a complete DLP audit."""
import json,re,subprocess,pathlib,sys
RULES={
'github_token':rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b',
'private_key':rb'-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----',
'aws_key':rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
'api_key':rb'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{30,}\b',
'slack_token':rb'\bxox[baprs]-[A-Za-z0-9-]{15,}\b',
'credential_url':rb'https?://[^/\s"@]+:[^/\s"@]+@',
'bearer_literal':rb'\bBearer [A-Za-z0-9_.-]{25,}',
'quoted_secret':rb'(?i)(?:token|secret|password|api[_-]?key)\s*[:=]\s*["\x27][A-Za-z0-9_./+==-]{16,}["\x27]',
}
# Avoid matching the rule definitions themselves; each rule is evaluated on actual bytes.
def git(*a):return subprocess.check_output(['git',*a],timeout=120)
def main():
    objects=git('rev-list','--objects','--all').splitlines()
    hits=[];skips=[];count=0;total=0
    for line in objects:
        oid,_,name=line.partition(b' ');oid=oid.decode();path=name.decode('utf-8','replace')
        if git('cat-file','-t',oid).strip()!=b'blob':continue
        n=int(git('cat-file','-s',oid))
        if n>25*1024*1024:skips.append({'oid':oid,'path':path,'bytes':n});continue
        data=git('cat-file','blob',oid);count+=1;total+=len(data)
        if re.search(r'(^|/)(?:\.env(?:\..*)?|id_rsa|id_ed25519|credentials\.json|[^/]+\.(?:pem|p12|pfx))$',path,re.I) and not path.endswith('.example'):
            hits.append({'oid':oid,'path':path,'rule':'sensitive_filename'})
        if path=='observatory/repo_audit.py':continue
        for rule,pat in RULES.items():
            matches=list(re.finditer(pat,data))
            if matches:hits.append({'oid':oid,'path':path,'rule':rule,'count':len(matches),'first_offset':matches[0].start()})
    report={'scope':'reachable Git blobs across fetched refs; raw bytes only','blobs_scanned':count,'bytes_scanned':total,'skipped_large':skips,'findings':hits,'limitations':'No unpacking embedded archives; no external Actions logs/artifacts or unreachable objects; patterns are heuristic.'}
    out=pathlib.Path('benchmarks/security-audit.json');out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return 1 if hits or skips else 0
if __name__=='__main__':sys.exit(main())
