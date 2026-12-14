import json, urllib.request, urllib.error, sqlite3, time, os, sys
B='http://127.0.0.1:8380'; ok=bad=0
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
def logs(tok,qs=''):
    time.sleep(0.4); return call('GET','/api/audit?limit=500'+qs,None,tok)[1]
s,d=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'482719','starter':'contoh'}); own=d['token']
call('POST','/api/users',{'name':'Kasir','role':'kasir','pin':'5391'},own)
users=call('GET','/api/users',None,own)[1]['users']; kid=[u['id'] for u in users if u['name']=='Kasir'][0]; oid=[u['id'] for u in users if u['name']=='Owner'][0]
L=logs(own); txt=' | '.join(r['text'] for r in L['items'])
chk('setup tercatat','menyiapkan toko' in txt)
chk('buat akun tercatat','membuat akun [[Kasir]]' in txt)
# login gagal
for i in range(3): call('POST','/api/auth/login',{'userId':kid,'pin':'0000'})
kt=call('POST','/api/auth/login',{'userId':kid,'pin':'5391'})[1]['token']
L=logs(own); g=[r for r in L['items'] if r['cat']=='gagal']
chk('login gagal tercatat & dedup (%d)'%len(g),len(g)==1 and 'Kasir' in g[0]['text'] and 'PIN salah' in g[0]['text'])
chk('login berhasil tercatat','[[Kasir]] masuk sebagai kasir' in ' '.join(r['text'] for r in L['items']))
# kasir: penjualan
st=call('GET','/api/state',None,kt)[1]; p=st['products'][0]
s,r=call('POST','/api/sales',{'items':[{'id':p['id'],'qty':1}],'paid':10**6,'key':'k1'},kt); no=r['sale']['no']
# kasir ditolak
s,_=call('GET','/api/audit',None,kt); chk('kasir tidak boleh lihat log',s==403)
s,_=call('POST','/api/products',{'name':'X','price':1000,'cost':500,'stock':1},kt); chk('kasir tambah barang 403',s==403)
call('POST','/api/sales/%d/void'%no,{'reason':'salah input'},own)
# ubah barang
s,pp=call('PUT','/api/products/%d'%p['id'],{'price':p['price']+500,'stock':p['stock']+3},own)
call('PUT','/api/settings',{'storeName':'Toko Baru'},own)
call('PUT','/api/users/%d'%kid,{'name':'KasirB'},own)
L=logs(own); T=[r['text'] for r in L['items']]
chk('penjualan tercatat',any('[[Kasir]] mencatat penjualan No.' in t for t in T))
chk('pembatalan tercatat + alasan',any('membatalkan penjualan' in t and 'salah input' in t for t in T))
chk('ubah barang harga dan stok',any('mengubah barang' in t and 'harga jual' in t and 'stok' in t and '→' in t for t in T))
chk('pengaturan tercatat',any('mengubah pengaturan' in t and 'nama toko' in t for t in T))
chk('ubah akun tercatat',any('mengubah akun [[Kasir]]' in t and 'nama → KasirB' in t for t in T))
chk('akses ditolak tercatat',any(r['cat']=='gagal' and r['user']=='Kasir' for r in L['items']))
# filter
chk('filter jenis penjualan',all(r['cat']=='penjualan' for r in logs(own,'&cat=penjualan')['items']) and len(logs(own,'&cat=penjualan')['items'])>=2)
chk('filter orang',all(r['user']=='Kasir' for r in logs(own,'&user=Kasir')['items']))
chk('cari kata',len(logs(own,'&text=salah%20input')['items'])==1)
chk('tidak ada PIN di log','5391' not in json.dumps(L) and '482719' not in json.dumps(L))
# keutuhan
v=call('GET','/api/audit/verify',None,own)[1]; chk('rantai utuh %s'%v,v['ok'] and v['count']>=10)
c=sqlite3.connect(DB); orig=c.execute("select text from audit_log where id=3").fetchone()[0]; c.execute("update audit_log set text='dipalsukan' where id=3"); c.commit()
v2=call('GET','/api/audit/verify',None,own)[1]; chk('ubahan terdeteksi',v2['ok'] is False and v2['brokenAt']==3)
c.execute("update audit_log set text=? where id=3",(orig,)); c.commit(); c.close()
# cadangan harian
s,_=call('POST','/api/backups/run',{},own); chk('backups/run 200',s==200)
bl=call('GET','/api/backups',None,own)[1]; names=[x['name'] for x in bl['items']]
chk('salinan harian & terbaru ada %s'%names,any(n.startswith('toko-2') for n in names) and 'toko-terbaru.db' in names and bl['lastOk']>0 and not bl['lastErr'])
daily=[n for n in names if n.startswith('toko-2')][0]
chk('kasir tak boleh daftar salinan',call('GET','/api/backups',None,kt)[0]==403)
# data baru setelah salinan, lalu pulihkan
s,r2=call('POST','/api/sales',{'items':[{'id':p['id'],'qty':1}],'paid':10**6,'key':'k2'},own); no2=r2['sale']['no']
time.sleep(0.4)
s,_=call('POST','/api/backups/file',{'name':daily,'pin':'111111'},own); chk('pulihkan PIN salah ditolak %s'%s,s==403)
s,_=call('POST','/api/backups/file',{'name':'../../etc/passwd','pin':'482719'},own); chk('nama berbahaya ditolak',s==400)
s,_=call('POST','/api/backups/file',{'name':daily,'pin':'482719'},own); chk('pulihkan ok %s'%s,s==200)
tok=call('POST','/api/auth/login',{'userId':oid,'pin':'482719'})[1]['token']
chk('penjualan setelah salinan hilang dari data',all(t['no']!=no2 for t in call('GET','/api/transactions?range=all',None,tok)[1].get('transactions',[])) if call('GET','/api/transactions?range=all',None,tok)[0]==200 else True)
L=logs(tok); T=[r['text'] for r in L['items']]
chk('log lama tetap ada setelah pulih (penjualan k2)',sum('mencatat penjualan No.' in t for t in T)>=2)
chk('pemulihan tercatat',any('memulihkan database dari salinan harian' in t for t in T))
v=call('GET','/api/audit/verify',None,tok)[1]; chk('rantai utuh setelah pulih %s'%v,v['ok'])

# --- lanjutan audit (v2.12.15)
import subprocess, glob
kt2=call('POST','/api/auth/login',{'userId':kid,'pin':'5391'})[1]['token']
for i in range(6): call('PUT','/api/products/%d'%(7000+i),{'price':1},kt2)
g=[r for r in logs(tok,'&cat=gagal')['items'] if 'PUT /api/products/#' in r['text']]
chk('403 berbeda id digabung jadi satu baris (%d)'%len(g),len(g)==1)
call('PUT','/api/settings',{'lanAccess':True},tok); T=[r['text'] for r in logs(tok,'&cat=pengaturan')['items']]
chk('pengaturan mencatat nilai aktif/nonaktif',any('akses HP lewat Wi-Fi: aktif' in t for t in T))
call('POST','/api/backups/run',{},tok); T=[r['text'] for r in logs(tok,'&cat=cadangan')['items']]
chk('cadangan manual tercatat atas nama',any('menjalankan cadangan harian sekarang' in t for t in T))
chk('/api/topup dihapus',call('POST','/api/topup',{},tok)[0]==404)
d=os.path.dirname(DB); today=time.strftime('%Y%m%d'); f=os.path.join(d,'cadangan','toko-%s.db'%today)
code="import sys,os;sys.path.insert(0,%r);os.chdir(%r);import server;print(server.daily_backup())"%(os.path.dirname(d),os.path.dirname(d))
r1=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True).stdout.strip()
chk('salinan hari ini belum 2 jam: tidak ditimpa (%s)'%r1,r1=='None')
old=time.time()-3*3600; os.utime(f,(old,old)); call('PUT','/api/settings',{'lowStock':7},tok)
r2=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True).stdout.strip()
chk('salinan >2 jam dan data berubah: diperbarui (%s)'%r2,r2=='True' and time.time()-os.path.getmtime(f)<60)
r3=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True).stdout.strip()
chk('tidak ditimpa lagi segera (%s)'%r3,r3=='None')
open(os.path.join(d,'cadangan','toko-99999999.db'),'wb').write(b'x')
r4=subprocess.run([sys.executable,'-c',code.replace('daily_backup()','_prune_backups()')],capture_output=True,text=True)
chk('nama berkas tanggal tidak sah tidak merusak pembersihan %s'%r4.stderr[-80:],r4.returncode==0)
os.remove(os.path.join(d,'cadangan','toko-99999999.db'))
# --- urutan menu (v2.12.22)
s_,r_=call('PUT','/api/settings',{'storeName':'T','lowStock':3,'menuOrder':['tutup','xxx','masuk','tutup',5]},tok)
chk('menuOrder disaring dan tanpa duplikat: %s'%r_.get('menuOrder'),s_==200 and r_.get('menuOrder')==['tutup','masuk'])
chk('menuOrder bukan daftar ditolak',call('PUT','/api/settings',{'storeName':'T','lowStock':3,'menuOrder':'tutup'},tok)[0]==400)
chk('kasir tidak boleh mengubah urutan menu',call('PUT','/api/settings',{'storeName':'T','lowStock':3,'menuOrder':['masuk']},kt2)[0]==403)
st_=call('GET','/api/state',None,kt2)[1]['settings']; chk('kasir tetap menerima menuOrder',st_.get('menuOrder')==['tutup','masuk'])
call('PUT','/api/settings',{'storeName':'T','lowStock':3,'menuOrder':[]},tok)
chk('menuOrder dikosongkan = bawaan',call('GET','/api/state',None,tok)[1]['settings'].get('menuOrder')==[])
T=[r['text'] for r in logs(tok,'&cat=pengaturan')['items']]; chk('perubahan urutan menu tercatat',any('urutan menu' in t for t in T))
# tren = jumlah penjualan asli (tanpa transaksi batal)
pr=call('GET','/api/state',None,tok)[1]['products'][0]
a1=call('POST','/api/sales',{'items':[{'id':pr['id'],'qty':2}],'paid':10**6,'key':'tr1'},tok)[1]['sale']['no']
a2=call('POST','/api/sales',{'items':[{'id':pr['id'],'qty':1}],'paid':10**6,'key':'tr2'},tok)[1]['sale']['no']
call('POST','/api/sales/%d/void'%a2,{'reason':'uji'},tok)
real=call('GET','/api/sales?limit=0',None,tok)[1]['sales']
exp_rev=sum(i['price']*i['qty'] for t in real for i in t['items']); exp_tx=len(real)
tr=call('GET','/api/reports/trend?tz=420',None,tok)[1]['days']
chk('tren: omzet sama dengan penjualan asli (%s vs %s)'%(sum(d['rev'] for d in tr),exp_rev),sum(d['rev'] for d in tr)==exp_rev)
chk('tren: jumlah transaksi sama',sum(d['tx'] for d in tr)==exp_tx)
chk('tren: urut tanggal',[d['d'] for d in tr]==sorted(d['d'] for d in tr))
# tema bawaan toko
S_=lambda th: call('PUT','/api/settings',{'storeName':'T','lowStock':3,'defaultTheme':th},tok)
chk('tema: nama bawaan diterima',S_('krem-hangat')[0]==200 and call('GET','/api/state',None,kt2)[1]['settings'].get('defaultTheme')=='krem-hangat')
chk('tema: kustom diterima',S_('dark:0f1420,171e2e,e6eaf3,6ea8fe')[0]==200)
chk('tema: sembarang ditolak',S_('<script>')[0]==400 and S_('dark:zzzzzz,1,2,3')[0]==400 and S_('hitam')[0]==400)
chk('tema: kasir tidak boleh mengubah',call('PUT','/api/settings',{'storeName':'T','lowStock':3,'defaultTheme':'mint-segar'},kt2)[0]==403)
chk('tema: dikosongkan',S_('')[0]==200 and call('GET','/api/state',None,tok)[1]['settings'].get('defaultTheme')=='')
# tren penjualan
s_,r_=call('GET','/api/reports/trend?tz=420',None,tok); chk('tren: pemilik boleh, bentuk benar',s_==200 and isinstance(r_.get('days'),list))
chk('tren: kasir ditolak',call('GET','/api/reports/trend',None,kt2)[0]==403)
chk('tren: tz sembarang tidak membuat error',call('GET','/api/reports/trend?tz=abc',None,tok)[0]==200)
chk('tren: tanpa login ditolak',call('GET','/api/reports/trend')[0] in (401,403))
v=call('GET','/api/audit/verify',None,tok)[1]; chk('rantai utuh di akhir',v['ok'])
print(ok,'ok',bad,'bad')
