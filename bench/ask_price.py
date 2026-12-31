"""Read format 11 spelling headers only. Decide file budget for frequency bands."""
from collections import Counter
import json,struct,sys
from pathlib import Path

def price(path):
    with path.open('rb') as f:
        f.seek(-72,2)
        _,_,size,_,_,_,words,vectors,magic=struct.unpack('<8Q8s',f.read(72))
        assert magic in (b'SIC.N9.6',b'SIC.S9.6')
        f.seek(vectors-64)
        end,blocks,count,_,_,rows,positions,start=struct.unpack('<8Q',f.read(64))
        f.seek(words+start)
        b=f.read(vectors-words-start-32)
    assert end+blocks+24*((count+1023)//1024)+32==len(b)
    def number(i):
        x=b[i];i+=1
        if x<128:return x,i
        x&=127;shift=7
        while b[i]>=128:
            x|=(b[i]&127)<<shift;shift+=7;i+=1
        return x|(b[i]<<shift),i+1
    scanned=extra=growth=lists=postings=0
    nr=np=0
    for k in range(0,count,1024):
        h,nr0,np0=struct.unpack_from('<3Q',b,end+blocks+24*(k//1024))
        if k:assert (nr,np)==(nr0,np0)
        nr,np=nr0,np0
        stop=min(count-k,1024)
        i=h+12*((stop+63)//64)
        for _ in range(stop):
            code=b[i]
            if code<26:
                nr+=code//5+1;np+=code%5+1;i+=1
                continue
            code,i=number(i)
            if code&1:
                nr+=(b[i]>>4)+1;np+=(b[i]&15)+1;i+=1
                continue
            length,i=number(i)
            pos,i=number(i)
            nr+=length;np+=pos
            df=(code-24)//2
            if df>=128:scanned+=df
            if df>896:
                n=(df+127)//128
                extra+=n
                lists+=1
                postings+=df
                growth+=((length+n).bit_length()+6)//7-(length.bit_length()+6)//7
    if count:assert (nr,np)==(positions-rows,start-positions),((nr,np),(positions-rows,start-positions))
    sums=4*(((size+extra+growth+16383)//16384)-((size+16383)//16384))
    return Counter(seg=path.stat().st_size,words=count,scanned=scanned,eligible=lists,postings=postings,bands=extra,headers=growth,sums=sums,total=extra+growth+sums)

root=Path(sys.argv[1])
if (root/'data/indexes').is_dir():root=root/'data'
d=root/'indexes/0'
m=json.loads((d/'manifest').read_bytes()[:-8])
assert m['format']==11,m['format']
out=Counter()
for p in m['pieces']:
    x=price(d/(str(p['id'])+'.seg'))
    print(p['id'],p['docs'],dict(x))
    out.update(x)
disk=sum(f.stat().st_size for f in root.rglob('*') if f.is_file())
print(json.dumps(dict(out,docs=m['docs'],disk=disk,bytes_per_paper=out['total']/m['docs'],pct=100*out['total']/disk)))
