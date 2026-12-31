"""Root on the lab host. merge.py show ID | merge ID : the memory chain of one machine, and one merged layer in place of all under it."""
import json,sys,struct,fcntl,time,os
held=lambda: json.load(open('/var/lib/virtax/worker/held.json'))
def find(o,mid):
    if isinstance(o,dict):
        for k,v in o.items():
            if k==mid and isinstance(v,(dict,list)): return v
            r=find(v,mid)
            if r is not None: return r
    if isinstance(o,list):
        for v in o:
            r=find(v,mid)
            if r is not None: return r
def regions(mid):
    r=find(held(),mid); return r['regions'] if isinstance(r,dict) else r
rs=regions(sys.argv[2])
for r in rs: print('region',r['name'],r['size']>>20,'MiB under',r['under'],'own',r['own'])
if sys.argv[1]=='merge':
    fd=os.open('/dev/virtax-control',os.O_RDWR); n=lambda s: s.encode().ljust(64,b'\0')
    for r in rs:
        new='%s.%x'%(sys.argv[2],time.time_ns()); size=8+64*64+128+(64+16+64*72)
        b=bytearray(size); struct.pack_into('II',b,0,0,len(r['under']))
        for i,l in enumerate(r['under']): b[8+64*i:72+64*i]=n(l)
        b[8+4096:8+4096+64]=n(new); at=8+4096+128; b[at:at+64]=n(r['name'])
        t=time.time(); fcntl.ioctl(fd,(3<<30)|(size<<16)|(ord('x')<<8)|13,b); print('merge failure',struct.unpack_from('I',b,0)[0],'ms',round(1000*(time.time()-t)))
        depth=struct.unpack_from('I',b,at+72)[0]
        print('chain now',[bytes(b[at+80+72*i:at+80+72*i+64]).split(b'\0')[0].decode() for i in range(depth)])
