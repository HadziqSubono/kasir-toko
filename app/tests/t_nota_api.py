import urllib.request,json,base64
B='http://localhost:8310'; res=[]
def chk(n,c): res.append(bool(c)); print('OK  ' if c else 'FAIL',n)
def call(m,p,body=None,tok=None):
    r=urllib.request.Request(B+p,method=m,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json',**({'X-Session':tok} if tok else {})})
    try:
        x=urllib.request.urlopen(r); return x.status,json.loads(x.read() or b'{}')
    except urllib.error.HTTPError as e:
        try: return e.code,json.loads(e.read())
        except Exception: return e.code,{}
s,r=call('POST','/api/auth/setup',{'storeName':'Toko Nota','name':'Budi','pin':'482719','starter':'contoh'}); tok=r['token']
s,us=call('POST','/api/users',{'name':'Sari','pin':'7391','role':'kasir'},tok)
s,us=call('GET','/api/users',None,tok); kid=[u['id'] for u in us['users'] if u['name']=='Sari'][0]
s,k=call('POST','/api/auth/login',{'userId':kid,'pin':'7391'}); ktok=k['token']
x=base64.b64encode(open('/mnt/user-data/attachments/271703a5-5fa5-5f79-9962-2dc3975bb6a8/8c35c140-18-nov-2026.xlsx','rb').read()).decode()
s,r=call('POST','/api/purchase/read-xlsx',{'file':x},tok); chk('baca xlsx contoh: 4 lembar, 22 barang', s==200 and len(r['sheets'])==4 and sum(len(z['items']) for z in r['sheets'])==22)
s,r2=call('POST','/api/purchase/read-xlsx',{'file':x},ktok); chk('kasir tidak boleh (403)', s==403)
s,r3=call('POST','/api/purchase/read-xlsx',{'file':base64.b64encode(b'bukan excel').decode()},tok); chk('berkas rusak -> pesan jelas', s==400 and 'Excel' in r3['error'])
s,r4=call('POST','/api/purchase/read-image',{'image':base64.b64encode(b'x'*50).decode()},tok); print(s,r4); chk('foto: tanpa OCR -> 501 dengan cara pasang (atau 400 gambar salah)', s in (501,400))
s,st=call('GET','/api/state',None,tok); P=st['products']; p0=P[0]; p1=P[1]
before=(p0['stock'],p0['cost'],p0['price'],len(P))
# atomic: baris kedua tidak valid -> tidak ada yang berubah
s,e=call('POST','/api/purchase',{'supplier':'Uji','items':[{'id':p0['id'],'name':p0['name'],'qty':10,'total':50000,'price':p0['price']+500},{'name':'BARU TANPA HARGA','qty':3,'total':9000,'price':0}]},tok)
chk('baris baru tanpa harga jual ditolak', s==400 and 'harga jual' in e['error'].lower())
s,st=call('GET','/api/state',None,tok); q0=[p for p in st['products'] if p['id']==p0['id']][0]
chk('semua dibatalkan (stok tidak berubah)', (q0['stock'],q0['cost'],q0['price'],len(st['products']))==before)
s,ok=call('POST','/api/purchase',{'supplier':'SONY MART','date':'2026-11-18','updateCost':True,'updatePrice':True,'items':[
 {'id':p0['id'],'name':p0['name'],'qty':10,'total':50000,'price':p0['price']+500},
 {'id':p1['id'],'name':p1['name'],'qty':5,'total':0,'price':0},
 {'name':'ENAAK KALENG PUTIH 370GR','qty':48,'total':495000,'price':14000,'unit':'pcs','cat':'Minuman'}]},tok)
print(ok); chk('komit: 2 diperbarui, 1 baru', s==201 and ok['updated']==2 and ok['created']==1 and ok['total']==545000)
s,st=call('GET','/api/state',None,tok); P2={p['id']:p for p in st['products']}
chk('stok +10, modal 5000, harga jual +500', P2[p0['id']]['stock']==before[0]+10 and P2[p0['id']]['cost']==5000 and P2[p0['id']]['price']==before[2]+500)
chk('total 0: modal & harga tidak diubah, stok +5', P2[p1['id']]['stock']==p1['stock']+5 and P2[p1['id']]['cost']==p1['cost'] and P2[p1['id']]['price']==p1['price'])
nb=[p for p in st['products'] if p['name']=='ENAAK KALENG PUTIH 370GR'][0]; chk('barang baru dibuat: stok 48, modal 10312, harga 14000', nb['stock']==48 and nb['cost']==10313 or nb['cost']==10312 and nb['price']==14000)
s,e=call('POST','/api/purchase',{'supplier':'X','items':[{'name':'enaak kaleng putih 370gr','qty':1,'total':1000,'price':1500}]},tok); chk('nama baru yang sudah ada ditolak (harus dihubungkan)', s==400)
s,e=call('POST','/api/purchase',{'supplier':'X','items':[{'name':'A BARU','qty':1,'total':100,'price':200},{'name':'a baru','qty':1,'total':100,'price':200}]},tok); chk('dua baris baru kembar ditolak', s==400)
s,e=call('POST','/api/purchase',{'supplier':'X','items':[{'id':999999,'name':'hantu','qty':1,'total':100}]},tok); chk('id tidak ada ditolak', s==400)
s,e=call('POST','/api/purchase',{'supplier':'X','items':[{'id':p0['id'],'name':'a','qty':0,'total':100}]},tok); chk('jumlah 0 ditolak', s==400)
s,h=call('GET','/api/purchases',None,tok); chk('riwayat memuat 1 nota 3 barang', len(h['purchases'])==1 and len(h['purchases'][0]['items'])==3)
s,w=call('POST','/api/purchase/write-xlsx',{'sheets':[{'name':'SONY MART','items':r['sheets'][1]['items']}],'margin':0.1},tok); open('/tmp/ekspor_uji.xlsx','wb').write(base64.b64decode(w['file']))
import openpyxl; wb=openpyxl.load_workbook('/tmp/ekspor_uji.xlsx'); chk('ekspor xlsx terbuka di Excel/openpyxl', wb.sheetnames==['SONY MART'] and wb['SONY MART']['B2'].value.startswith('MIE'))
s,bk=call('GET','/api/backup',None,tok); chk('cadangan memuat riwayat pembelian', len(bk['purchases'])==1)
s,_=call('POST','/api/restore',bk,tok); s,tk=call('POST','/api/auth/login',{'userId':r2 and 1 or 1,'pin':'482719'}); tok=tk['token']
s,h=call('GET','/api/purchases',None,tok); chk('setelah restore riwayat tetap', len(h['purchases'])==1)
print('LULUS' if all(res) else 'GAGAL',sum(res),'/',len(res))
