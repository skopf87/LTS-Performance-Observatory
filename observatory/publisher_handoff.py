"""Local Git CAS and SQLite checked handoff control. Synthetic receipts, no Lean."""
import argparse,sqlite3,tempfile,json,subprocess,os
from pathlib import Path
from observatory.landing_lab import laboratory,require

def trial(case):
    with laboratory(4) as lab:
        db=lab.root/'queue.db'
        def connect():
            c=sqlite3.connect(db)
            c.execute('PRAGMA synchronous=FULL')
            c.execute('CREATE TABLE IF NOT EXISTS queue(id INTEGER PRIMARY KEY, head TEXT NOT NULL, dep TEXT NOT NULL, state TEXT NOT NULL, tip TEXT)')
            return c
        with connect() as c:
            for i,head in enumerate(lab.heads):
                lab.check(i,lab.initial[f'dep{i}'])
                c.execute('INSERT INTO queue VALUES(?,?,?, ?,NULL)',(i,head,lab.initial[f'dep{i}'],'ready'))
        reads=pushes=rechecks=0
        def fetch():
            nonlocal reads
            reads+=1
            p=lab.network(False,'fetch','-q','--no-tags',lab.url,'+refs/heads/main:refs/lab/live')
            require(p.returncode==0,p.stderr)
            return lab.git('rev-parse','refs/lab/live')
        def plan():
            nonlocal rechecks
            live=fetch();files=lab.files(live);tip=live
            with connect() as c:
                rows=c.execute("SELECT id,head,dep FROM queue WHERE state='ready' ORDER BY id").fetchall()
                for i,head,dep in rows:
                    current=files[f'dep{i}']
                    if current!=dep:
                        lab.check(i,current);rechecks+=1
                        c.execute('UPDATE queue SET dep=? WHERE id=?',(current,i))
                    files[f'proof{i}']=lab.proofs[f'proof{i}']
                    tip=lab.commit(files,f'publish {i}',tip,head)
                c.execute("UPDATE queue SET state='attempted',tip=? WHERE state='ready'",(tip,))
            return live,tip
        def recover():
            live=fetch()
            with connect() as c:
                tips=c.execute("SELECT DISTINCT tip FROM queue WHERE state='attempted'").fetchall()
                for (tip,) in tips:
                    # Ancestry, not equality: external writes after successful push allowed.
                    rc=subprocess.run(['git','-C',str(lab.client),'merge-base','--is-ancestor',tip,live],capture_output=True,timeout=10).returncode
                    require(rc in (0,1),'ancestry probe failed')
                    c.execute("UPDATE queue SET state=? WHERE state='attempted' AND tip=?",('published' if rc==0 else 'ready',tip))
        def external(change=False):
            live=lab.git('rev-parse','main',repo=lab.remote)
            files=lab.files(live)
            files['dep0' if change else 'external']=lab.blob('0:1' if change else 'external')
            tip=lab.commit(files,'external writer',live)
            lab.git('push','-q',str(lab.remote),tip+':refs/heads/main')
        live,tip=plan()
        if case in ('race','dependency'):external(case=='dependency')
        if case=='crash_before_push':
            recover()
        else:
            pushes+=1
            p=lab.network(case=='refusal','push','-q',lab.url,tip+':refs/heads/main',drop=case=='lost_ack')
            if case in ('race','dependency','refusal','lost_ack'):require(p.returncode!=0,'expected failure')
            else:require(p.returncode==0,p.stderr)
            if case=='lost_ack':external()
            recover()
        with connect() as c:pending=c.execute("SELECT count(*) FROM queue WHERE state='ready'").fetchone()[0]
        if pending:
            _,tip=plan();pushes+=1
            p=lab.network(False,'push','-q',lab.url,tip+':refs/heads/main');require(p.returncode==0,p.stderr)
            recover()
        with connect() as c:states=c.execute('SELECT state,count(*) FROM queue GROUP BY state').fetchall()
        require(states==[('published',4)],states)
        final=lab.git('rev-parse','main',repo=lab.remote);files=lab.files(final)
        require(all(files[k]==v for k,v in lab.proofs.items()),'published files differ')
        require(rechecks==(1 if case=='dependency' else 0),'incorrect recheck count')
        return dict(case=case,published=4,reads=reads,pushes=pushes,rechecks=rechecks,duplicate_push_avoided=case=='lost_ack' and pushes==1)
def run(out):
    rows=[trial(c) for c in ('baseline','race','dependency','refusal','lost_ack','crash_before_push')]
    out.write_text(json.dumps(rows,indent=2));print(json.dumps(rows,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);run(p.parse_args().out)
