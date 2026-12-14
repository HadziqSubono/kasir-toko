import json,urllib.request,sys
sys.path.insert(0,'.')
B='http://localhost:8310'; res=[]
def chk(n,c): res.append(bool(c)); print('OK  ' if c else 'FAIL',n)
def call(m,p,b=None,tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    r=urllib.request.Request(B+p,data=json.dumps(b).encode() if b is not None else None,headers=h,method=m)
    try:
        x=urllib.request.urlopen(r); return x.status,json.loads(x.read() or b'{}')
    except urllib.error.HTTPError as e: return e.code,json.loads(e.read() or b'{}')
st,r=call('POST','/api/auth/setup',{'storeName':'T','name':'Budi','pin':'482719','starter':'kosong'}); tok=r['token']
st,p=call('POST','/api/products',{'name':'Pertalite','cat':'BBM','unit':'liter','cost':10000,'price':14000,'stock':1000},tok); pid=p['id']
st,r=call('GET','/api/drawer',tok=tok); chk('laci kosong',st==200 and r['total']==0)
cnt={'100000':2,'50000':1,'20000':3,'10000':5,'5000':2,'2000':20,'1000':30}
st,r=call('POST','/api/drawer/count',{'counts':cnt,'note':'awal'},tok); chk('hitung awal',st==200 and r['total']==200000+50000+60000+50000+10000+40000+30000)
tot0=r['total']
st,r=call('POST','/api/drawer/count',{'counts':{'3000':1}},tok); chk('pecahan invalid ditolak',st==400)
st,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':100000},tok); chk('jual 14000 bayar 100000',st==201)
s=r['sale']; cn={int(k):v for k,v in s['changeNotes'].items()}; print('kembalian',cn)
chk('jumlah kembalian 86000',sum(k*v for k,v in cn.items())==86000)
chk('total laci naik 14000',call('GET','/api/drawer',tok=tok)[1]['total']==tot0+14000)
st,r2=call('GET','/api/drawer',tok=tok); c=r2['counts']; chk('uang 100000 bertambah 1',c['100000']==3)
no=s['no']
# kasir memilih kembalian manual
st,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':50000,'changeNotes':{'20000':1,'10000':1,'5000':1,'1000':1}},tok); cn=r['sale']['changeNotes']; chk('kembalian manual dipakai',st==201 and cn=={'20000':1,'10000':1,'5000':1,'1000':1})
# kembalian manual tidak valid (jumlah salah) -> rencana server
st,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':50000,'changeNotes':{'20000':1}},tok); cn=r['sale']['changeNotes']; chk('manual salah -> server',sum(int(k)*v for k,v in cn.items())==36000)
# bayar campur: 14000 dibayar 10000+5000
st,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':15000,'received':{'10000':1,'5000':1},'changeNotes':{'1000':1}},tok); chk('bayar campur',st==201)
before=call('GET','/api/drawer',tok=tok)[1]['total']
st,r=call('POST','/api/sales/%d/void'%no,{'reason':'uji'},tok); chk('void 200',st==200)
after=call('GET','/api/drawer',tok=tok)[1]['total']; chk('void mengembalikan 14000',before-after==14000)
# laci kosong tidak bisa memberi kembalian -> tetap jalan, short
call('POST','/api/drawer/count',{'counts':{}},tok)
st,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':100000},tok); chk('laci kosong: bayar 100000 tetap jalan',st==201)
print(r['sale']['changeNotes'], 'short',r['sale']['changeShort'])
chk('shortfall tercatat',r['sale']['changeShort']>0 or sum(int(k)*v for k,v in r['sale']['changeNotes'].items())==86000)
# backup/restore
st,bk=call('GET','/api/backup',tok=tok); chk('backup memuat laci','drawer' in bk)
# algoritma: abundan
import server
c={100000:0,50000:0,20000:0,10000:0,5000:0,2000:50,1000:3}
print('plan 86000 stok 2000 melimpah:',server.plan_change(c,86000))
c={100000:2,50000:1,20000:3,10000:5,5000:2,2000:20,1000:30}
print('plan 86000 normal:',server.plan_change(c,86000))
c={100000:2,50000:1,20000:3,10000:5,5000:2,2000:0,1000:0}
print('plan 87000 tanpa uang kecil:',server.plan_change(c,87000))
print(sum(res),'/',len(res))
