"""Scheduled telemetry process gate: no subprocesses or non-REST HTTP requests.
The runner's own checkout and artifact operations occur in separate steps.
"""
import pathlib,sys,urllib.parse,urllib.request
from .telemetry import collect
from .collector import REPO

def audit(event,args):
    if event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn','os.fork','os.forkpty','os.spawn'):
        raise PermissionError('scheduled telemetry must not launch processes')
    if event=='urllib.Request':
        url,_,_,method=args
        u=urllib.parse.urlsplit(url)
        if u.scheme!='https' or method!='GET':raise PermissionError('GET HTTPS only')
        if u.hostname=='api.github.com':
            if not u.path.startswith('/repos/'+REPO+'/'):raise PermissionError('upstream REST scope only')
        elif not (u.hostname and (u.hostname.endswith('.blob.core.windows.net') or u.hostname in ('actions.githubusercontent.com','objects.githubusercontent.com','release-assets.githubusercontent.com') or u.hostname.endswith('.actions.githubusercontent.com'))):
            raise PermissionError('unapproved artifact redirect host')

if __name__=='__main__':
    sys.addaudithook(audit)
    collect(pathlib.Path(sys.argv[1]),pathlib.Path(sys.argv[2]))
