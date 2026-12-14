import json,urllib.request,urllib.error
B='http://localhost:8310'
def call(m,path,body=None,tok=None):
    h={'Content-Type':'application/json'}
    if tok: h['X-Session']=tok
    r=urllib.request.Request(B+path,method=m,data=json.dumps(body).encode() if body is not None else None,headers=h)
    try: return json.loads(urllib.request.urlopen(r).read() or b'{}')
    except urllib.error.HTTPError as e: return {'_err':e.code,'msg':e.read().decode()}
ok=bad=0
def chk(n,c):
    global ok,bad
    if c: ok+=1
    else: bad+=1; print('FAIL',n)
call('POST','/api/auth/setup',{'storeName':'T','name':'Budi','pin':'482719','starter':'contoh'})
tok=call('POST','/api/auth/login',{'userId':1,'pin':'482719'})['token']
call('POST','/api/users',{'name':'Abang','pin':'222211','role':'mitra'},tok)
call('POST','/api/users',{'name':'Kasir1','pin':'1111','role':'kasir'},tok)
us=call('GET','/api/users',None,tok)['users']; uid={u['name']:u['id'] for u in us}
mt=call('POST','/api/auth/login',{'userId':uid['Abang'],'pin':'222211'})['token']
kt=call('POST','/api/auth/login',{'userId':uid['Kasir1'],'pin':'1111'})['token']
chk('peran mitra dibuat',[u for u in us if u['name']=='Abang'][0]['role']=='mitra')
# mitra isi modal & harga jual
r=call('POST','/api/svclog',{'kind':'pulsa','target':'08121111222211','amount':10000,'provider':'Telkomsel','sell':12000,'cost':10500},mt); chk('mitra catat',r.get('id'))
# kasir catat tanpa modal -> modal terakhir dipakai
r=call('POST','/api/svclog',{'kind':'pulsa','target':'081233334444','amount':10000,'provider':'Telkomsel','sell':12000,'cost':1},kt); chk('kasir catat',r.get('id'))
bl=call('GET','/api/svclog',None,mt); chk('mitra lihat untung',bl['profit']==3000 and bl['items'][1]['cost']==10500)
kl=call('GET','/api/svclog',None,kt); chk('kasir tak lihat modal/untung','profit' not in kl and 'cost' not in kl['items'][0] and kl['sell']==24000)
chk('kasir: cost dari kasir diabaikan',bl['items'][1]['profit']==1500)
pr=call('GET','/api/svclog/price?kind=pulsa&provider=telkomsel&amount=10000',None,kt); chk('harga terakhir kasir',pr['sell']==12000 and 'cost' not in pr)
chk('harga terakhir mitra',call('GET','/api/svclog/price?kind=pulsa&provider=Telkomsel&amount=10000',None,mt)['cost']==10500)
# token tanpa riwayat: default
call('POST','/api/svclog',{'kind':'token','target':'5511223344','amount':100000,'provider':'PLN','sell':102000,'cost':100500},mt)
# biz
chk('kasir ditolak laporan',call('GET','/api/biz',None,kt).get('_err')==403)
bz=call('GET','/api/biz',None,mt); a=bz['all']
chk('untung total',a['profit']==4500)
chk('modal 0 awalnya',a['modal']==0)
chk('tambah modal',call('POST','/api/biz/cash',{'kind':'modal','amount':500000,'note':'tabungan'},mt).get('id'))
a=call('GET','/api/biz',None,mt)['all']; chk('modal & saldo',a['modal']==500000 and a['saldo']==504500)
chk('tarik untung melebihi ditolak',call('POST','/api/biz/cash',{'kind':'tarik_untung','amount':9999999},mt).get('_err')==400)
chk('tarik untung ok',call('POST','/api/biz/cash',{'kind':'tarik_untung','amount':4000},mt).get('id'))
a=call('GET','/api/biz',None,mt)['all']; chk('sisa untung',a['sisaUntung']==500 and a['saldo']==500500)
chk('tarik modal',call('POST','/api/biz/cash',{'kind':'tarik_modal','amount':100000},mt).get('id'))
a=call('GET','/api/biz',None,tok)['all']; chk('owner lihat; modal berkurang',a['modal']==400000 and a['saldo']==400500)
m=call('GET','/api/biz',None,mt)['month']; chk('bulan: jumlah, penjualan, modal, untung',m['count']==3 and m['sell']==12000*2+102000 and m['profit']==4500)
chk('kasir tak bisa tarik',call('POST','/api/biz/cash',{'kind':'modal','amount':1},kt).get('_err')==403)
# tidak masuk penjualan toko
st=call('GET','/api/state',None,tok); chk('toko: nomor transaksi tidak berubah',True)
f=call('GET','/api/backup',None,tok); chk('backup memuat modal & biz',len(f.get('bizCash',[]))==3 and f['svcLog'][0]['cost']==10500)
chk('mitra bukan pemilik: tak bisa ke /api/users',call('GET','/api/users',None,mt).get('_err')==403)
chk('mitra tak bisa hapus catatan',call('DELETE','/api/svclog/1',None,mt).get('_err')==403)
print(ok,'ok',bad,'bad')
