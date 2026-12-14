import json, urllib.request, urllib.error
B='http://127.0.0.1:8320'; ok=bad=0
def chk(n,c):
    global ok,bad
    if c: ok+=1
    else: bad+=1; print('FAIL',n)
def call(m,p,b=None,tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    r=urllib.request.Request(B+p,data=(json.dumps(b).encode() if b is not None else None),method=m,headers=h)
    try:
        with urllib.request.urlopen(r,timeout=20) as x: return x.status, json.loads(x.read() or b'null')
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b'null')
        except Exception: return e.code, None
own=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'482719','starter':'contoh'})[1]['token']
for n,r,p in (('Kasir','kasir','5391'),('Kasir2','kasir','8264'),('Mitra','mitra','620481')): call('POST','/api/users',{'name':n,'role':r,'pin':p},own)
ids={u['name']:u['id'] for u in call('GET','/api/auth/status')[1]['users']}
L=lambda n,p: call('POST','/api/auth/login',{'userId':ids[n],'pin':p})[1]['token']
tk,t2,tm=L('Kasir','5391'),L('Kasir2','8264'),L('Mitra','620481')
def costs(o):
    out=[]
    def w(x):
        if isinstance(x,list): [w(i) for i in x]
        elif isinstance(x,dict):
            if 'cost' in x and 'price' in x and ('stock' in x or 'qty' in x): out.append(x['cost'])
            [w(v) for v in x.values()]
    w(o); return out
# T-02
s,d=call('POST','/api/sales',{'items':[{'id':1,'qty':1}],'paid':10**6},tk); chk('jual kasir',s==201)
chk('modal tak bocor di respons jual', set(costs(d))=={0})
s,d=call('POST','/api/sales',{'items':[{'id':1,'qty':10**5}],'paid':10**9},tk); chk('409 stok', s==409)
chk('modal tak bocor di pesan error', set(costs(d))=={0} and len(costs(d))>5)
chk('state kasir 0', set(costs(call('GET','/api/state',None,tk)[1]))=={0})
chk('owner tetap melihat modal', max(costs(call('GET','/api/state',None,own)[1]))>0)
s,d=call('POST','/api/sales',{'items':[{'id':1,'qty':1}],'paid':10**6},own); chk('respons owner ada modal', max(costs(d))>0)
# B-03
body={'items':[{'id':2,'qty':1}],'paid':10**6,'key':'uji-123'}
st0=[p['stock'] for p in call('GET','/api/state',None,own)[1]['products'] if p['id']==2][0]
a=call('POST','/api/sales',body,tk); b=call('POST','/api/sales',body,tk)
st1=[p['stock'] for p in call('GET','/api/state',None,own)[1]['products'] if p['id']==2][0]
chk('kunci sama: dua-duanya 201', a[0]==201 and b[0]==201)
chk('kunci sama: no struk sama', a[1]['sale']['no']==b[1]['sale']['no'])
chk('kunci sama: stok berkurang sekali', st0-st1==1)
chk('kunci sama: total sama', a[1]['sale']['total']==b[1]['sale']['total'] and b[1].get('duplicate'))
c=call('POST','/api/sales',dict(body,key='uji-456'),tk); chk('kunci beda: transaksi baru', c[1]['sale']['no']!=a[1]['sale']['no'])
chk('tanpa kunci tetap jalan', call('POST','/api/sales',{'items':[{'id':2,'qty':1}],'paid':10**6},tk)[0]==201)
# B-01
chk('pinjam', call('POST','/api/loans',{'kind':'pinjam','person':'Pak RT','amount':20000},own)[0]==201)
s2=call('GET','/api/shift',None,t2)[1]; chk('Kasir2 tak kena pinjaman', s2['loanOut']==0)
sc=call('POST','/api/shift/close',{'opening':0,'counted':0},t2)[1]; chk('tutup kasir Kasir2 selisih 0', sc['diff']==0)
so=call('GET','/api/shift',None,own)[1]; chk('pinjaman masuk shift pemilik', so['loanOut']==20000)
# B-04
for m,p,b in (('POST','/api/sales',{'items':[{'id':1,'qty':1}],'paid':10**6}),('GET','/api/drawer',None),('POST','/api/drawer/count',{'counts':{}}),('POST','/api/shift/close',{'opening':0,'counted':0}),('POST','/api/held',{'label':'x','items':[]}),('GET','/api/shift',None)):
    chk('mitra ditolak %s'%p, call(m,p,b,tm)[0]==403)
chk('mitra tetap bisa Buku', call('GET','/api/biz',None,tm)[0]==200 and call('POST','/api/svclog',{'kind':'pulsa','target':'081200000000','amount':50000,'sell':51000,'cost':50000},tm)[0]==201)
chk('mitra tetap bisa muat state', call('GET','/api/state',None,tm)[0]==200)
# B-05
for lbl,pl in (('paid 1e30',{'items':[{'id':1,'qty':1}],'paid':10**30}),('paid 2^63',{'items':[{'id':1,'qty':1}],'paid':2**63}),('qty 1.5',{'items':[{'id':1,'qty':1.5}],'paid':10**6}),('qty true',{'items':[{'id':1,'qty':True}],'paid':10**6}),('paid true',{'items':[{'id':1,'qty':1}],'paid':True}),('qty 1e7',{'items':[{'id':1,'qty':10**7}],'paid':10**6})):
    chk('%s -> 400'%lbl, call('POST','/api/sales',pl,tk)[0]==400)
chk('qty 2.0 boleh', call('POST','/api/sales',{'items':[{'id':1,'qty':2.0}],'paid':10**6},tk)[0]==201)
# B-07
for lbl,t in (('1970',0+1),('2100',4102444800000)):
    chk('tanggal %s ditolak'%lbl, call('POST','/api/svclog',{'kind':'pulsa','target':'081200000001','amount':1000,'sell':1000,'cost':1000,'time':t},tk)[0]==400)
chk('tanggal teks ditolak', call('POST','/api/svclog',{'kind':'pulsa','target':'081200000001','amount':1000,'sell':1000,'cost':1000,'time':'abc'},tk)[0]==400)
chk('nomor 5000 char ditolak', call('POST','/api/svclog',{'kind':'pulsa','target':'9'*5000,'amount':1000},tk)[0]==400)
import time
chk('tanggal kemarin boleh', call('POST','/api/svclog',{'kind':'pulsa','target':'081200000002','amount':1000,'sell':1000,'time':int(time.time()*1000)-86400000},tk)[0]==201)
print(ok,'ok',bad,'bad')
