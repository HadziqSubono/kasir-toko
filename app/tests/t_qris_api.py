import json, urllib.request, base64, sqlite3
def call(method, path, body=None, tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    req=urllib.request.Request('http://127.0.0.1:8310'+path,data=json.dumps(body).encode() if body is not None else None,method=method,headers=h)
    try:
        r=urllib.request.urlopen(req); b=r.read()
        try: return r.status, json.loads(b)
        except Exception: return r.status, b
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b'{}')
ok=[]
def chk(m,c): ok.append(bool(c)); print(('OK   ' if c else 'FAIL ')+m)
s,a=call('POST','/api/auth/setup',{'storeName':'T','name':'Budi','pin':'482719','starter':'contoh'}); tok=a['token']
s,bk=call('GET','/api/backup',tok=tok); pid=bk['products'][0]['id']; price=bk['products'][0]['price']
s,d0=call('GET','/api/drawer',tok=tok); print('   laci awal:',str(d0)[:100])
# tunai
s,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':1}],'paid':price+5000},tok); chk('tunai berjalan', s==201 or s==200); print('   ',s, r.get('sale',{}).get('method'))
s,d1=call('GET','/api/drawer',tok=tok)
# qris
s,r=call('POST','/api/sales',{'items':[{'id':pid,'qty':2}],'paid':1,'method':'qris'},tok); chk('QRIS tersimpan walau paid dikirim sembarang', s in (200,201) and r['sale']['method']=='qris' and r['sale']['paid']==r['sale']['total']==price*2 and r['sale']['change']==0); qno=r['sale']['no']
s,d2=call('GET','/api/drawer',tok=tok); chk('laci tidak berubah oleh QRIS', d1==d2)
s,sh=call('GET','/api/shift',tok=tok); print('   shift:',sh)
chk('shift memisahkan QRIS', sh['qrisTotal']==price*2 and sh['cashTotal']==price and sh['total']==price*3 and sh['qrisCount']==1)
s,ls=call('GET','/api/sales?limit=0',tok=tok); m=[t.get('method') for t in ls['sales']]; chk('riwayat memuat method qris', 'qris' in m and None in m)
s,fin=call('GET','/api/finance',tok=tok); print('   fin keys',list(fin.keys())[:5]); 
s,sh2=call('POST','/api/shift/close',{'opening':0,'counted':price},tok); chk('tutup kasir: laci pas = selisih 0 (QRIS tidak dihitung)', sh2.get('diff')==0); print('   ',sh2.get('diff'))
s,vd=call('POST','/api/sales/%d/void'%qno,{'reason':'tes'},tok); chk('batal QRIS jalan', s==200)
s,qr=call('GET','/api/qris',tok=tok); chk('QRIS belum diatur = 404', s==404)
png=base64.b64encode(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')).decode()
s,st=call('PUT','/api/qris',{'image':'data:image/png;base64,'+png,'name':'TOKO CONTOH'},tok); chk('simpan QRIS', s==200 and st.get('qris') and st.get('qrisName')=='TOKO CONTOH'); 
s,img=call('GET','/api/qris',tok=tok); chk('ambil QRIS (PNG)', s==200 and img[:4]==b'\x89PNG')
s,bad=call('PUT','/api/qris',{'image':'data:image/png;base64,AAAA'},tok); chk('gambar palsu ditolak', s==400)
s,x=call('GET','/api/qris'); chk('tanpa login ditolak', s in (401,403))
s,st=call('PUT','/api/qris',{'image':''},tok); chk('hapus QRIS', s==200 and not st.get('qris'))
print(sum(ok),'/',len(ok))
