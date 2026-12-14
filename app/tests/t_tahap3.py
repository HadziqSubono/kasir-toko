import json, urllib.request, urllib.error, sqlite3, time
B='http://127.0.0.1:8330'; ok=bad=0
def chk(n,c):
    global ok,bad
    if c: ok+=1
    else: bad+=1; print('FAIL',n)
def call(m,p,b=None,tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    r=urllib.request.Request(B+p,data=(json.dumps(b).encode() if b is not None else None),method=m,headers=h)
    try:
        with urllib.request.urlopen(r,timeout=30) as x: return x.status, json.loads(x.read() or b'null')
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read() or b'null')
        except Exception: return e.code, None
DB='/tmp/appt/data/toko.db'
# PIN pemilik minimal 6
s,d=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'4827','starter':'contoh'}); chk('setup 4 angka ditolak',s==400)
s,d=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'482719','starter':'contoh'}); chk('setup 6 angka ok',s==201)
own=d['token']
c=sqlite3.connect(DB); salt=c.execute("select salt from users where name='Owner'").fetchone()[0]; chk('KDF baru (salt 64)',len(salt)==64)
chk('kasir 4 angka boleh',call('POST','/api/users',{'name':'Kasir','role':'kasir','pin':'5391'},own)[0]==201)
chk('mitra 4 angka ditolak',call('POST','/api/users',{'name':'Mitra','role':'mitra','pin':'6204'},own)[0]==400)
chk('mitra 6 angka ok',call('POST','/api/users',{'name':'Mitra','role':'mitra','pin':'620481'},own)[0]==201)
ids={u['name']:u['id'] for u in call('GET','/api/auth/status')[1]['users']}
tk=call('POST','/api/auth/login',{'userId':ids['Kasir'],'pin':'5391'})[1]['token']
s,d=call('POST','/api/auth/login',{'userId':ids['Owner'],'pin':'482719'}); chk('login owner ok & tak lemah',s==200 and d['weak']==False)
# PIN lama (4 angka, KDF lama) -> login tetap bisa, ditandai lemah, KDF dinaikkan
import hashlib,secrets
salt_old=secrets.token_hex(16); h=hashlib.pbkdf2_hmac('sha256',b'1357',bytes.fromhex(salt_old),120000).hex()
c.execute("update users set salt=?,pin_hash=? where name='Owner'",(salt_old,h)); c.commit()
s,d=call('POST','/api/auth/login',{'userId':ids['Owner'],'pin':'1357'}); chk('PIN lama 4 angka masih bisa login',s==200)
chk('ditandai lemah',d['weak']==True)
own=d['token']
salt2=sqlite3.connect(DB).execute("select salt from users where name='Owner'").fetchone()[0]; chk('KDF dinaikkan saat login',len(salt2)==64)
chk('login ulang setelah naik KDF',call('POST','/api/auth/login',{'userId':ids['Owner'],'pin':'1357'})[0]==200)
chk('ganti PIN ke 4 angka ditolak',call('POST','/api/auth/change-pin',{'oldPin':'1357','newPin':'2468'},own)[0]==400)
s,d=call('POST','/api/auth/change-pin',{'oldPin':'1357','newPin':'246801'},own); chk('ganti PIN ke 6 angka',s==200); own=d['token']
chk('kasir ganti PIN 4 angka ok',call('POST','/api/auth/change-pin',{'oldPin':'5391','newPin':'7413'},tk)[0]==200)
# cadangan + pulihkan tetap menjaga KDF
bk=call('GET','/api/backup',None,own)[1]; chk('restore',call('POST','/api/restore',bk,own)[0]==200)
chk('login setelah restore (KDF baru)',call('POST','/api/auth/login',{'userId':ids['Owner'],'pin':'246801'})[0]==200)
own=call('POST','/api/auth/login',{'userId':ids['Owner'],'pin':'246801'})[1]['token']
# reset
st=call('GET','/api/state',None,own)[1]; chk('ada barang',len(st['products'])>0)
call('POST','/api/sales',{'items':[{'id':st['products'][0]['id'],'qty':1}],'paid':10**6},own)
call('POST','/api/shift/close',{'opening':0,'counted':0},own)
chk('tanpa PIN ditolak',call('POST','/api/reset',{},own)[0]==403)
chk('PIN salah ditolak',call('POST','/api/reset',{'pin':'000000'},own)[0]==403)
tk=call('POST','/api/auth/login',{'userId':ids['Kasir'],'pin':'7413'})[1]['token']; chk('kasir tak bisa reset',call('POST','/api/reset',{'pin':'7413'},tk)[0]==403)
n0=sqlite3.connect(DB).execute("select count(*) from sales").fetchone()[0]; chk('data masih utuh sebelum PIN benar',n0>=1)
s,d=call('POST','/api/reset',{'pin':'246801'},own); chk('reset dengan PIN benar',s==200)
cn=sqlite3.connect(DB)
chk('penjualan dihapus',cn.execute("select count(*) from sales").fetchone()[0]==0)
chk('shift dihapus',cn.execute("select count(*) from shifts").fetchone()[0]==0)
import glob; snaps=glob.glob('/tmp/appt/data/cadangan/sebelum-reset-*.db'); chk('salinan pengaman dibuat',len(snaps)==1)
sc=sqlite3.connect(snaps[0]).execute("select count(*) from sales").fetchone()[0]; chk('salinan berisi penjualan lama',sc>=1)
chk('akun tetap ada',cn.execute("select count(*) from users").fetchone()[0]==3)
print(ok,'ok',bad,'bad')
