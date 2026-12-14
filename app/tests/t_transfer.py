import time, json, urllib.request, urllib.error, sqlite3, sys
B='http://127.0.0.1:8350'; ok=bad=0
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
s,d=call('POST','/api/auth/setup',{'storeName':'T','name':'Owner','pin':'482719','starter':'contoh'}); own=d['token']
st=call('GET','/api/state',None,own)[1]
chk('biaya bawaan transfer/tarik',st['settings']['fees'].get('transfer')==5000 and st['settings']['fees'].get('tarik')==5000)
sh0=call('GET','/api/shift',None,own)[1]
DBP='/tmp/appt/data/toko.db'
def legacy(total,paid,cash_adj,name):
    """Penjualan lama dari menu Layanan versi sebelumnya (endpoint /api/topup sudah dihapus): dibuat langsung di database."""
    c=sqlite3.connect(DBP); now=int(time.time()*1000)
    cur=c.execute("INSERT INTO sales(time,total,paid,change_amt,cashier,cash_adj) VALUES(?,?,?,?,?,?)",(now,total,paid,paid-total,'Owner',cash_adj))
    c.execute("INSERT INTO sale_items(sale_id,product_id,name,unit,price,cost,qty) VALUES(?,?,?,?,?,?,1)",(cur.lastrowid,None,name,'trx',total,0)); c.commit(); i=cur.lastrowid; c.close(); return i
s,_=call('POST','/api/topup',{'type':'tarik','provider':'X','target':'0811','amount':900000,'fee':5000,'paid':0},own); chk('/api/topup sudah dihapus (404)',s==404)
sh0=call('GET','/api/shift',None,own)[1]
legacy(205000,210000,None,'Transfer BCA - 1234567890')
no=legacy(5000,5000,-500000,'Tarik Tunai Rp500.000 DANA - 081234567890')
sh=call('GET','/api/shift',None,own)[1]
chk('kas laci riwayat lama: +205rb -500rb = %s'%(sh['cashTotal']-sh0['cashTotal']),sh['cashTotal']-sh0['cashTotal']==205000-500000)
s,_=call('POST','/api/sales/%d/void'%no,{'reason':'salah'},own)
sh2=call('GET','/api/shift',None,own)[1]
chk('void tarik lama mengembalikan laci (%s)'%(s,),sh2['cashTotal']-sh0['cashTotal']==205000)
no2=legacy(3000,3000,-100000,'Tarik Tunai Rp100.000 BCA - 0811111111')
bk=call('GET','/api/backup',None,own)[1]
chk('cadangan memuat cashAdj',any(x.get('cashAdj')==-100000 for x in (bk.get('history') or bk.get('transactions') or bk.get('sales') or [])))
s,_=call('POST','/api/restore',bk,own); chk('restore ok',s==200)
c=sqlite3.connect(DBP); chk('cash_adj selamat restore',c.execute("select cash_adj from sales where id=?",(no2,)).fetchone()[0]==-100000)
# non-owner cost hidden & Buku kinds
tok=call('POST','/api/auth/login',{'userId':1,'pin':'482719'})[1]['token']
s,_=call('POST','/api/svclog',{'kind':'transfer','target':'1234567890','amount':100000,'sell':105000,'cost':100000,'provider':'BCA'},tok); chk('Buku jenis transfer',s==201)
s,_=call('POST','/api/svclog',{'kind':'tarik','target':'081234567890','amount':100000,'sell':103000,'cost':100000,'provider':'DANA'},tok); chk('Buku jenis tarik',s==201)
s,_=call('PUT','/api/settings',{'fees':{'transfer':7000,'tarik':6000}},tok); st=call('GET','/api/state',None,tok)[1]
chk('biaya tersimpan',st['settings']['fees']['transfer']==7000 and st['settings']['fees']['tarik']==6000)
print(ok,'ok',bad,'bad')
