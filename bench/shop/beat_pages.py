"""Measure the resident ranges of a private copy without touching its data pages."""
import ctypes, json, mmap, os, struct, threading, time
from pathlib import Path

page=mmap.PAGESIZE
lib=ctypes.CDLL(None,use_errno=True)
lib.mincore.argtypes=(ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p)
lib.mincore.restype=ctypes.c_int
class Pages:
    def __init__(self,folder,mode,out):
        self.mode,self.log,self.segments=mode,out+'.pages',[]
        self.start=time.monotonic_ns()
        for p in sorted((Path(folder)/'data').rglob('*.seg')):
            n=p.stat().st_size
            with p.open('rb') as f:
                docs,cols,words,vectors,kind=struct.unpack('<5Q',os.pread(f.fileno(),40,n-40))
                assert 0<docs<cols<=words<=vectors<=n
            self.segments.append((p,[0,docs,cols,words,vectors,n]))
        assert self.segments
        self.event('layout',[(p.name,b) for p,b in self.segments])
        self.observe('copied')

    def event(self,name,data):
        with open(self.log,'a') as f:print(json.dumps([time.monotonic_ns(),name,data]),file=f)
    def observe(self,where):
        report=[]
        for p,bounds in self.segments:
            if not p.is_file():continue
            with p.open('rb') as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_COPY) as m:
                n=(len(m)+page-1)//page
                buf=(ctypes.c_ubyte*n)()
                addr=ctypes.addressof(ctypes.c_char.from_buffer(m))
                if lib.mincore(addr,len(m),buf):raise OSError(ctypes.get_errno())
                pages=bytes(buf)
                report.append([p.name,[(start,end,pages[start:end].count(1)) for start,end in zip([x//page for x in bounds],[x//page for x in bounds[1:-1]]+[n])]])
        self.event(where,report)
    def ask(self):
        def reads():
            return int(next(s.split()[1] for s in Path('/proc/thread-self/io').read_text().splitlines() if s.startswith('read_bytes:')))
        was=reads()
        began=time.monotonic_ns();calls=size=0
        for p,bounds in self.segments:
            if not p.is_file():continue
            with p.open('rb') as f:
                for i in range(0,bounds[1],128*1024):
                    n=min(bounds[1]-i,128*1024)
                    os.posix_fadvise(f.fileno(),i,n,os.POSIX_FADV_WILLNEED)
                    size+=n;calls+=1
        self.event('ask',[began,calls,size,reads()-was])
    def time_it(self,origin,now,folder):
        def run():
            time.sleep(max(0,origin-now()-.25))
            self.observe('before_offers')
            flag=Path(folder)/'pages_now'
            flag.touch()
            time.sleep(max(0,origin-now()))
            self.event('offered',page)
            if self.mode=='beside':self.ask()
            time.sleep(max(0,origin-now()+1.5))
            flag.unlink(missing_ok=True)
            self.observe('after_first')
        t=threading.Thread(target=run)
        t.start()
        return t
