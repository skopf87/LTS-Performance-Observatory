"""Explicit one-time source capture; bounded REST GET only, no Git transport."""
import hashlib,json,pathlib,urllib.request,urllib.error,sys
ROOT='https://api.github.com/repos/lefttosolve2/open-math-agents'
PINS={'development':'2b42932b43294bc0abe9f752f76848ecc15c8aab','holdout':'ad2d963139f5f5f5761261e2a2478170cf634e15'}
REV='ce9cd3b9ac7b6066ff7dfa5b1116065c8c24b250'
def get(path,raw=False):
    req=urllib.request.Request(ROOT+path,headers={'Accept':'application/vnd.github.raw+json' if raw else 'application/vnd.github+json','User-Agent':'lts-observatory-phase14'},method='GET')
    with urllib.request.urlopen(req,timeout=60) as f:
        b=f.read(4*1024*1024+1)
        if len(b)>4*1024*1024:raise ValueError('source cap')
        return b
def main(dest):
    manifest={}
    for name,pin in PINS.items():
        d=dest/name;d.mkdir(parents=True,exist_ok=True)
        for file in ('queue','paths','meta'):
            b=get('/contents/'+file+'?ref='+pin,True);(d/file).write_bytes(b);manifest[name+'/'+file]={'revision':pin,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
        meta=(d/'meta').read_text().split()
        if 'count' not in meta or int(meta[meta.index('count')+1])!=len((d/'queue').read_text().splitlines()):raise ValueError('queue metadata mismatch')
    b=get('/contents/.github/batch_ready.py?ref='+REV,True);(dest/'batch_ready.py').write_bytes(b)
    manifest['batch_ready.py']={'revision':REV,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2))
def verify(dest):
    manifest=json.loads((dest/'manifest.json').read_text())
    expected={name+'/'+file:pin for name,pin in PINS.items() for file in ('queue','paths','meta')}
    expected['batch_ready.py']=REV
    if set(manifest)!=set(expected):raise ValueError('unexpected input manifest')
    for file,pin in expected.items():
        b=(dest/file).read_bytes();entry=manifest[file]
        if entry['revision']!=pin or entry['bytes']!=len(b) or entry['sha256']!=hashlib.sha256(b).hexdigest():raise ValueError('invalid input: '+file)
        # Git blob object IDs from the original bounded REST metadata inspection.
        known={'development/queue':'3365ccb1ea098e07e7b51c888591cfb5a216fdfa','development/paths':'ef24960fed2bdba446e5e4e0cd149ba1b372b6e6','development/meta':'02d6714583aa3cde5c1d7fef48a290ced95abb92','holdout/queue':'9ec007b86cb398b17761bbb539ad721732fa0411','holdout/paths':'917377826621a3d146d499a0fa369c9513322426','holdout/meta':'beec3ed4e8e2eb0f9ff47d62fd92e389bbfba0f3'}
        if file in known and hashlib.sha1(('blob '+str(len(b))+'\0').encode()+b).hexdigest()!=known[file]:raise ValueError('pinned Git blob mismatch: '+file)
    for name in PINS:
        d=dest/name;meta=(d/'meta').read_text().split()
        if 'count' not in meta or int(meta[meta.index('count')+1])!=len((d/'queue').read_text().splitlines()):raise ValueError('queue metadata mismatch')
    print('Verified seven pinned input files')
if __name__=='__main__':
    if sys.argv[1]=='verify':verify(pathlib.Path(sys.argv[2]))
    else:
        dest=pathlib.Path(sys.argv[1])
        try:main(dest);verify(dest)
        except urllib.error.HTTPError as e:
            if e.code in (403,429):sys.exit('REST refused; stopped without retry. Retry-After='+str(e.headers.get('Retry-After','not supplied')))
            raise

