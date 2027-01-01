"""Explicit one-time source capture; bounded REST GET only, no Git transport."""
import base64,hashlib,json,pathlib,urllib.request,sys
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
if __name__=='__main__':main(pathlib.Path(sys.argv[1]))
