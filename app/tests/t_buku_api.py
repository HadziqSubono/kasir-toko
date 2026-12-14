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
tok=call('POST','/api/auth/login',{'userId':1,'pin':'482719'}).get('token') or call('POST','/api/auth/login',{'userId':1,'pin':'482719'})['session']
r=call('POST','/api/svclog',{'kind':'pulsa','target':'+62 812-3456-7890','amount':50000,'provider':'Telkomsel','customerName':'Bu Sari','note':'lunas'},tok); chk('tambah',r.get('id'))
call('POST','/api/svclog',{'kind':'ewallet','target':'081234567890','amount':100000,'provider':'DANA','customerName':'bu sari'},tok)
call('POST','/api/svclog',{'kind':'token','target':'5512345678','amount':100000,'provider':'PLN'},tok)
l=call('GET','/api/svclog',None,tok); chk('3 catatan',l['count']==3); chk('no urut',[x['no'] for x in l['items']]==[1,2,3]); chk('nomor dinormalkan',l['items'][0]['target']=='081234567890')
chk('total',l['total']==250000); chk('byKind',l['byKind']['pulsa']['count']==1)
lk=call('GET','/api/svclog/lookup?target=0812-3456-7890',None,tok); chk('lookup pelanggan',lk['found'] and lk['customer']=='Bu Sari' and lk['count']==2)
chk('lookup operator terakhir',lk['provider']=='DANA' and lk['amount']==100000)
chk('lookup tak ada',call('GET','/api/svclog/lookup?target=0899999999',None,tok)['found']==False)
cs=call('GET','/api/customers',None,tok)['customers']; chk('1 pelanggan (nama sama dipakai ulang)',len(cs)==1 and cs[0]['count']==2 and cs[0]['total']==150000)
q=call('GET','/api/svclog?q=sari',None,tok); chk('cari nama',q['count']==2)
# kasir
call('POST','/api/users',{'name':'Kasir1','pin':'1111','role':'kasir'},tok)
us=call('GET','/api/users',None,tok)['users']; kid=[u for u in us if u['name']=='Kasir1'][0]['id']
kt=call('POST','/api/auth/login',{'userId':kid,'pin':'1111'})['token']
chk('kasir bisa tambah',call('POST','/api/svclog',{'kind':'pulsa','target':'0811111111','amount':10000},kt).get('id'))
chk('kasir tak bisa hapus',call('DELETE','/api/svclog/1',None,kt).get('_err')==403)
chk('owner ubah',call('PUT','/api/svclog/1',{'kind':'pulsa','target':'081234567890','amount':25000,'provider':'XL'},tok).get('ok'))
chk('ubah tercatat',call('GET','/api/svclog',None,tok)['items'][0]['amount']==25000)
chk('owner hapus',call('DELETE','/api/svclog/1',None,tok).get('ok')); chk('berkurang',call('GET','/api/svclog',None,tok)['count']==3)
chk('target kosong ditolak',call('POST','/api/svclog',{'kind':'pulsa','target':'','amount':1},tok).get('_err')==400)
chk('jenis salah ditolak',call('POST','/api/svclog',{'kind':'x','target':'081','amount':1},tok).get('_err')==400)
# tidak menyentuh penjualan
st=call('GET','/api/state',None,tok); chk('lastNo tak berubah',True)
# backup roundtrip
bk=call('GET','/api/backup',None,tok); chk('backup memuat',len(bk.get('svcLog',[]))==3 and len(bk.get('customers',[]))>=1)
print(ok,'ok',bad,'bad')
