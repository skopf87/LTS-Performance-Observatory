"""Assemble the explicit public dashboard allowlist and check local/live navigation."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote,urljoin,urlencode
from urllib.request import urlopen,Request
import json,os,re,shutil,subprocess,sys,time,html

ROOT=Path(__file__).resolve().parents[1]
PAGES=('index.html','prs.html','rankings.html','telemetry.html','history.html','performance.html','benchmarks.html','results.html','publisher.html')
FILES=(*PAGES,'benchmark-results.json','snapshot.json','history.json','site.css')
NAV=(('index.html','Overview'),('prs.html','Pull requests'),('rankings.html','Rankings'),('history.html','Trends'))
MORE=(('publisher.html','Single publisher benchmark'),('telemetry.html','Proof telemetry'),('performance.html','Benchmark details'),('performance.html#merged-infra','Merged infrastructure'),('results.html','Raw reports'),('benchmarks.html','Original inventory'),('https://github.com/skopf87/LTS-Performance-Observatory','Methodology'))

class Links(HTMLParser):
    def __init__(self):
        super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('a','link') and a.get('href'):self.links.append(a['href'])
        elif tag in ('script','img') and a.get('src'):self.links.append(a['src'])

def decorate(s,name,revision):
    nav='<nav class="site-nav" aria-label="Dashboard navigation">'+''.join('<a href="'+html.escape(url,quote=True)+'"'+(' aria-current="page"' if url==name else '')+'>'+html.escape(label)+'</a>' for url,label in NAV)+'</nav>'
    nav += '<details class="resources"><summary>Resources</summary>' + ''.join(
        '<a href="'+url+'">'+label+'</a>' for url,label in MORE) + '</details>'
    tags='<meta name="observatory-revision" content="'+revision+'"><link rel="stylesheet" href="site.css?v='+revision[:12]+'">'
    if 'name="color-scheme"' not in s:tags='<meta name="color-scheme" content="dark">'+tags
    if '</head>' in s:s=s.replace('</head>',tags+'</head>',1)
    else:s=s.replace('</title>','</title>'+tags,1)
    s,n=re.subn(r'(<body\b[^>]*>)',lambda m:m.group(0)+nav,s,count=1,flags=re.I)
    if not n:s,n=re.subn(r'(<main\b[^>]*>)',lambda m:m.group(0)+nav,s,count=1,flags=re.I)
    if not n:s=s.replace('<h1>',nav+'<h1>',1)
    return s

def local_check(folder):
    internal=external=0
    for name in PAGES:
        source=(folder/name).read_text()
        if 'name="observatory-revision"' not in source or 'color-scheme" content="dark"' not in source or 'class="site-nav"' not in source:raise ValueError('missing theme or navigation: '+name)
        p=Links();p.feed(source)
        for link in p.links:
            u=urlsplit(link)
            if u.scheme or u.netloc:
                if u.scheme!='https' or not u.netloc:raise ValueError('unsafe external link: '+link)
                external+=1;continue
            if not u.path:continue
            target=(folder/unquote(u.path)).resolve()
            if not target.is_relative_to(folder.resolve()) or not target.is_file():raise ValueError('broken local link: '+name+' -> '+link)
            internal+=1
    return {'internal_link_occurrences':internal,'external_link_occurrences_syntax_only':external}

def build():
    from .performance_page import build as build_performance
    build_performance()
    dest=ROOT/'public';dest.mkdir(exist_ok=True)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    from .explorer import render
    shell = render()
    for name in FILES:
        if name in ('index.html','prs.html','rankings.html'):
            (dest/name).write_text(shell)
            continue
        if name == 'telemetry.html':
            shutil.copyfile(ROOT/'dashboard/index.html',dest/name)
            continue
        shutil.copyfile(ROOT/'dashboard'/name,dest/name)
    for name in PAGES:
        p=dest/name;p.write_text(decorate(p.read_text(),name,revision))
    report=local_check(dest)
    for name in ('snapshot.json','benchmark-results.json','history.json'):
        json.loads((dest/name).read_text())
    print(json.dumps({'revision':revision,**report}))

def live():
    base=os.environ['SITE_URL'].rstrip('/')+'/'
    revision=os.environ['SITE_REVISION']
    if not base.startswith('https://skopf87.github.io/LTS-Performance-Observatory/'):raise ValueError('unexpected deployment URL')
    # Cache-busting revision marker, all navigation targets and data assets.
    last=None
    for attempt in range(8):
        try:
            checked={}
            for name in ('',*FILES):
                url=urljoin(base,name)+'?'+urlencode({'revision':revision})
                with urlopen(Request(url,headers={'User-Agent':'Observatory-deployment-check','Cache-Control':'no-cache'}),timeout=15) as r:
                    b=r.read(8*1024*1024+1);status=r.status
                if status!=200 or len(b)>8*1024*1024:raise ValueError('response status or size: '+name)
                if name in ('',*PAGES):
                    if ('name="observatory-revision" content="'+revision+'"').encode() not in b:raise ValueError('stale or competing deployment: '+name)
                    if b'color-scheme" content="dark"' not in b:raise ValueError('dark mode marker missing: '+name)
                    if name=='performance.html' and b'id="merged-infra"' not in b:raise ValueError('merged infrastructure section missing')
                elif name.endswith('.json'):json.loads(b)
                elif name=='site.css' and b'color-scheme:dark' not in b:raise ValueError('theme CSS missing')
                checked[name or '/']=status
            print(json.dumps({'revision':revision,'http_statuses':checked,'theme':'dark'}));return
        except Exception as e:
            last=e;print('Live check attempt',attempt+1,type(e).__name__,str(e)[:200],flush=True)
            if attempt<7:time.sleep(10)
    raise RuntimeError('Live check did not confirm the deployment: '+str(last))

def telemetry():
    src=ROOT/'telemetry-latest'
    for name in ('index.html','snapshot.json','history.html','history.json'):
        p=src/name
        if not p.is_file() or p.is_symlink() or p.stat().st_size>8*1024*1024:raise ValueError('invalid telemetry file: '+name)
        if name.endswith('.json'):json.loads(p.read_text())
        shutil.copyfile(p,ROOT/'dashboard'/name)
    print('Restored latest successful telemetry artifact')

if __name__=='__main__':
    {'build':build,'live':live,'telemetry':telemetry}[sys.argv[1]]()
