import json, urllib.request, urllib.error, sqlite3, time, subprocess, sys
PORT=sys.argv[1]; HOST=sys.argv[2]; B='http://%s:%s'%(HOST,PORT); ok=bad=0
def chk(n,c):
    global ok,bad
    if c: ok+=1
    else: bad+=1; print('FAIL',n)
def call(m,p,b=None,tok=None,base=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    r=urllib.request.Request((base or B)+p,data=(json.dumps(b).encode() if b is not None else None),method=m,headers=h)
    try:
        with urllib.request.urlopen(r,timeout=30) as x: return x.status, json.loads(x.read() or b'null')
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b'null')
        except Exception: return e.code, None
DB='/tmp/appt/data/toko.db'
s,d=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'482719','starter':'contoh'}); own=d['token']
call('POST','/api/users',{'name':'Kasir','role':'kasir','pin':'5391'},own)
call('POST','/api/users',{'name':'Mitra','role':'mitra','pin':'620481'},own)
# T-06
lo=call('GET','/api/auth/status',base='http://127.0.0.1:'+PORT)[1]
chk('lokal: peran terlihat',{u['role'] for u in lo['users']}=={'owner','kasir','mitra'} and lo['users'][0]['role']=='owner')
ip=subprocess.check_output("hostname -I",shell=True).decode().split()[0]
re_=call('GET','/api/auth/status',base='http://%s:%s'%(ip,PORT))
chk('jarak jauh terjangkau',re_[0]==200)
if re_[0]==200:
    ru=re_[1]['users']; chk('jarak jauh: tanpa peran',all(u['role']=='user' for u in ru) and len(ru)==3)
    chk('jarak jauh: urut nama',[u['name'] for u in ru]==sorted([u['name'] for u in ru],key=str.lower))
    uid=[u['id'] for u in ru if u['name']=='Kasir'][0]
    chk('login via id tetap jalan',call('POST','/api/auth/login',{'userId':uid,'pin':'5391'},base='http://%s:%s'%(ip,PORT))[0]==200)
# B-02
s,d=call('POST','/api/sales',{'items':[{'id':1,'qty':1}],'paid':0,'method':'qris','payRef':'48-21 xyz','key':'a1'},own); chk('qris + ref 201',s==201)
s,d=call('GET','/api/sales?range=all',None,own)
tx=[t for t in (d if isinstance(d,list) else d.get('sales',d.get('transactions',[]))) if t.get('method')=='qris']
chk('payRef dibersihkan & tersimpan',tx and tx[0].get('payRef')=='4821xyz')
s,d=call('POST','/api/sales',{'items':[{'id':1,'qty':1}],'paid':10**6,'payRef':'9999','key':'a2'},own)
c=sqlite3.connect(DB); chk('tunai: ref diabaikan',c.execute("select pay_ref from sales where req_key='a2'").fetchone()[0] is None)
# C-02 restore id
c.execute("insert into svc_log(time,kind,target,amount) values(?,?,?,?)",(int(time.time()*1000),'pulsa','0812',5000)); c.execute("insert into svc_log(time,kind,target,amount) values(?,?,?,?)",(int(time.time()*1000),'pulsa','0813',6000)); c.commit()
c.execute("delete from svc_log where target='0812'"); c.commit()
ids=[r[0] for r in c.execute("select id from svc_log")]
bk=call('GET','/api/backup',None,own)[1]
chk('backup memuat id',all('id' in x for x in bk['svcLog']))
s,_=call('POST','/api/restore',bk,own); chk('restore ok '+str(s),s==200)
c2=sqlite3.connect(DB); ids2=[r[0] for r in c2.execute("select id from svc_log")]
chk('id svc_log dipertahankan %s->%s'%(ids,ids2),ids==ids2)
tx2=[t for t in (call('GET','/api/sales?range=all',None,own)[1] if False else [])]
chk('payRef selamat restore',c2.execute("select pay_ref from sales where method='qris'").fetchone()[0]=='4821xyz')
# restore cadangan lama tanpa id
for l in bk['svcLog']: l.pop('id',None)
own=call('POST','/api/auth/login',{'userId':[u['id'] for u in lo['users'] if u['name']=='Owner'][0],'pin':'482719'})[1]['token']
s,_=call('POST','/api/restore',bk,own); chk('restore tanpa id ok',s==200)
# B-06
now=int(time.time()*1000); y=now-30*3600*1000
c3=sqlite3.connect(DB)
c3.execute("update sales set time=? where req_key='a2'",(y,)); c3.commit()
tok=call('POST','/api/auth/login',{'userId':[u['id'] for u in lo['users'] if u['name']=='Owner'][0],'pin':'482719'})[1]['token']
c3.execute("insert into shifts(user_name,start_ms,end_ms,sales_count,sales_total,opening,counted) values('Owner',?,?,0,0,0,0)",(y-3600*1000,y-1800*1000)); c3.commit()
sh=call('GET','/api/shift',None,tok)[1]
chk('B-06: penjualan kemarin yang belum ditutup ikut terhitung (count=%s)'%sh['count'],sh['count']>=2 and sh['start']==y-1800*1000)
print(ok,'ok',bad,'bad')
