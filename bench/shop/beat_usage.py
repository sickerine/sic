"""Read only this job's own unified cgroups on the runner, and guest CPU counters."""
import os,time,json,threading
from pathlib import Path
def groups(pid):
    v=Path(f'/proc/{pid}/cgroup').read_text().splitlines()
    group=next((s[3:] for s in v if s.startswith('0::/')),None)
    if not group:return {}
    own=Path('/sys/fs/cgroup') / group.lstrip('/')
    root=Path('/sys/fs/cgroup')
    if '..' in own.parts:return {}
    out={}
    for p in (own,*own.parents):
        if p!=root and root not in p.parents:break
        try:out[str(p.relative_to(root))]={k:int(v) for k,v in (line.split() for line in (p/'cpu.stat').read_text().splitlines())}
        except OSError:pass
    return out
def begin(pid,path):
    cpus=['cpu'+i for k in ('SERVER_CORES','CLIENT_CORES') for i in os.environ[k].split(',')]
    def read():
        with open('/proc/stat') as f:
            return {l.split()[0]:list(map(int,l.split()[1:9])) for l in f if l.split()[0] in cpus+['cpu']}
    def snap():return dict(clock=time.monotonic_ns(),server=groups(pid),client=groups('self'),ticks=read(),hz=os.sysconf('SC_CLK_TCK'),cores=cpus)
    first=snap()
    done=threading.Event()
    def collect():
        with open(path+'.steal','w') as f:
            while not done.is_set():
                a=time.monotonic_ns()
                with open('/proc/stat') as stats:
                    rows={}
                    for l in stats:
                        if not l.startswith('cpu'):break
                        k=l.split()[0]
                        if k in cpus:rows[k]=int(l.split()[8])
                print(a,time.monotonic_ns(),*(rows[k] for k in cpus),file=f)
                time.sleep(.002)
    t=threading.Thread(target=collect,daemon=True);t.start()
    def finish():
        done.set();t.join()
        Path(path+'.usage').write_text(json.dumps([first,snap()]))
    return finish
