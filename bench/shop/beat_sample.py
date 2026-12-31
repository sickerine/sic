"""Sample the worker of our own test server from the client cores, counting blocked states separately."""
import os, threading, time
from pathlib import Path

def sample_worker(store,out):
    with (Path(store)/'phases').open('rb') as f:
        f.seek(0,2)
        f.seek(max(0,f.tell()-2_000_000))
        choices=[l.split() for l in f if l.startswith(b'TAIL worker ')]
    if not choices: return lambda: None
    tid=int(choices[-1][7])
    root=Path('/proc')/str(tid)
    if os.path.realpath(root/"exe")!=os.path.realpath(os.environ["SIC"]):
        print(f"worker identity changed {tid}, skipping optional sampling")
        return lambda: None
    stop=threading.Event()
    def collect():
        with (root/'stat').open('rb',buffering=0) as st, (root/'wchan').open('rb',buffering=0) as chan, (root/'schedstat').open('rb',buffering=0) as sched, open(out+'.samples','w') as f:
            print(tid,file=f)
            while not stop.is_set():
                begin=time.monotonic_ns()
                x=os.pread(st.fileno(),1024,0).rpartition(b')')[2].split()
                state=x[0].decode()
                wait=os.pread(chan.fileno(),96,0).strip().decode() if state!='R' else '-'
                cpu,rq,switches=map(int,os.pread(sched.fileno(),128,0).split())
                print(begin,state,x[36].decode(),wait or '-',cpu,rq,switches,time.monotonic_ns(),file=f)
                time.sleep(.00030)
    t=threading.Thread(target=collect,daemon=True)
    t.start()
    def finish():
        stop.set()
        t.join()
    return finish
