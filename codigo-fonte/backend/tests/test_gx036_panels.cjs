// Contract tests with mocked PocketBase interfaces. No network or real data.
const test = require('node:test'); const assert = require('node:assert/strict');
const fs = require('node:fs'); const vm = require('node:vm'); const crypto = require('node:crypto'); const path = require('node:path');
const hash = s => crypto.createHash('sha256').update(s).digest('hex');
const hmac = (s,k) => crypto.createHmac('sha256',k).update(s).digest('hex');
const code = fs.readFileSync(path.join(__dirname,'../addons/pocketbase/license/gx036_panels.pb.js'),'utf8');
const a = 'a'.repeat(32), b = 'b'.repeat(32), pa = 'a'.repeat(15), pb = 'b'.repeat(15), key = 'c'.repeat(64);
const principal = id => hash('usersid\n'+id);
function run(opts={}) {
  let route, calls=[], requested=[], saved=[];
  const grants = opts.grants || [{company:a,principal:principal('alice'),panels:[pa]},{company:b,principal:principal('bob'),panels:[pb]}];
  const record = (id, values) => ({id,getString:k=>String(values[k]??''),getInt:k=>Number(values[k]),getBool:k=>!!values[k]});
  const user = opts.user || 'alice';
  const auth = opts.unauth ? null : {...record(user,{verified:!opts.unverified,email:user+'@example.test'}),collection:()=>({name:'users',id:'usersid'})};
  const ctx={routerAdd:(m,p,fn)=>{if(opts.profile?p.endsWith('/profile'):opts.settings?p.endsWith('/settings'):opts.rename?p.endsWith('/rename'):m==='GET')route=fn},DynamicModel:function(v){return v},$apis:{requireAuth:()=>null,bodyLimit:()=>null},toString:String,
    $os:{readFile:f=>f.endsWith('identity-pb.key')?key:JSON.stringify(grants),getenv:()=>''},
    $security:{sha256:hash,hs256:hmac,equal:(x,y)=>x===y,randomString:()=> 'nonce'},
    $http:{send:r=>{calls.push(r); const {payload,mac}=JSON.parse(r.body); assert.equal(mac,hmac('gx036.check\n'+payload,key)); const fields=JSON.parse(payload); const expected=user==='alice'?a:b; return {statusCode:opts.deny||fields[2]!==expected?403:200,json:{receipt:opts.badReceipt?'bad':hmac('gx036.allow\n'+mac,key)}}}},
  };
  vm.runInNewContext(code,ctx);
  const out=route({auth,bindBody:b=>Object.assign(b,opts.profile||opts.settings||opts.rename),response:{header:()=>({set(){}})},json:(status,body)=>({status,body}),app:{runInTransaction(fn){fn(this)},save(row){saved.push(opts.profile?[row.getInt('max_client_connections'),row.getInt('max_server_clients'),row.getString('template_language'),row.getString('trial_template')]:opts.settings?row.getString('primary_dns'):row.getString('name'))},dataDir:()=>'/fake',findRecordsByFilter:(n,_f,_s,_l,_o,{value})=>{
    if(n==='xui_panel_configuration') { const values={panel:opts.wrongConfig?pb:value,group_id:'7',primary_dns:'https://'+value+'.example.test',random_dns:'["https://backup.example.test"]',default_password_ciphertext:'secret',max_client_connections:4,display_order:0}; const c={...record('config',values),set:(k,v)=>{values[k]=Array.isArray(v)?JSON.stringify(v):v}}; return opts.noConfig?[]:opts.duplicateConfig?[c,c]:[c]; }
    if(n==='gx212_companies')return [record(value,{revision:1,body_digest:'d'.repeat(64)})];
    if(n==='gx212_licenses')return [record('license',{expires_epoch:Math.floor(Date.now()/1000)+(opts.expired?-10:3600),generation:1,portal_plan:'plan',suspended:!!opts.suspended})];
    return [record('holder',{portal_username:'holder',subject_ref:hash('gx212.holder\n'+value+'\nholder')})];
  },findRecordById:(_n,id)=>{requested.push(id); const values={name:'Panel',updated:'',connection_status:'ok',enabled:true,base_url:'secret',credential_ref:'secret'}; return {...record(id,values),set:(k,v)=>{values[k]=v}} }}});
  return {status:out.status,body:JSON.parse(JSON.stringify(out.body)),requested,calls,saved};
}
test('each principal gets only explicitly assigned panel',()=>{for(const [user,id] of [['alice',pa],['bob',pb]]){const r=run({user}); assert.equal(r.status,200); assert.deepEqual(r.requested,[id]); assert.deepEqual(Object.keys(r.body.data[0]).sort(),['configuration','enabled','id','name','revision','status']); assert.equal(r.calls[0].url,'http://127.0.0.1:19372/internal/gx-license-v2')}});
for(const [name,opts] of [['unauthenticated',{unauth:true}],['unverified',{unverified:true}],['unassigned',{user:'eve'}],['expired',{expired:true}],['suspended',{suspended:true}],['control denied',{deny:true}],['bad receipt',{badReceipt:true}],['duplicate panel',{grants:[{company:a,principal:principal('alice'),panels:[pa]},{company:b,principal:principal('bob'),panels:[pa]}]}],['wrong company',{grants:[{company:b,principal:principal('alice'),panels:[pb]}]}]])test(name,()=>{const r=run(opts);assert.equal(r.status,403);assert.deepEqual(r.requested,[])});

test('configuration is scoped and secrets excluded',()=>{for(const [user,id] of [['alice',pa],['bob',pb]]){const r=run({user});assert.equal(r.status,200);const c=r.body.data[0].configuration;assert.equal(c.primaryDns,'https://'+id+'.example.test');assert.deepEqual(c.randomDns,['https://backup.example.test']);assert.equal(c.maxClientConnections,4);assert.ok(!JSON.stringify(r.body).includes('secret'));}});
test('missing configuration stays null',()=>{const r=run({noConfig:true});assert.equal(r.status,200);assert.equal(r.body.data[0].configuration,null)});
test('duplicate or wrong configuration rejected',()=>{for(const opts of [{duplicateConfig:true},{wrongConfig:true}])assert.equal(run(opts).status,403)});

const rev = id => hash(JSON.stringify([id,'Panel','']));
test('rename assigned panel only',()=>{const r=run({rename:{panelId:pa,name:' New panel ',revision:rev(pa)}});assert.equal(r.status,200);assert.deepEqual(r.saved,['New panel'])});
test('rename other company denied',()=>{const r=run({rename:{panelId:pb,name:'New',revision:rev(pb)}});assert.equal(r.status,403);assert.deepEqual(r.requested,[]);assert.deepEqual(r.saved,[])});
test('rename stale revision denied',()=>{const r=run({rename:{panelId:pa,name:'New',revision:'0'.repeat(64)}});assert.equal(r.status,409);assert.deepEqual(r.saved,[])});
test('rename invalid name denied',()=>{const r=run({rename:{panelId:pa,name:'',revision:rev(pa)}});assert.equal(r.status,400);assert.deepEqual(r.saved,[])});
test('rename revoked license denied',()=>{const r=run({deny:true,rename:{panelId:pa,name:'New',revision:rev(pa)}});assert.equal(r.status,403);assert.deepEqual(r.saved,[])});

const settings = () => ({panelId:pa,revision:run().body.data[0].configuration.revision,primaryDns:'https://new.example.test',randomDns:'https://alt.example.test',timezone:'America/Sao_Paulo',displayOrder:3});
test('settings update assigned configuration',()=>{const r=run({settings:settings()});assert.equal(r.status,200);assert.deepEqual(r.saved,['https://new.example.test'])});
test('settings reject foreign panel',()=>{const r=run({settings:{...settings(),panelId:pb}});assert.equal(r.status,403);assert.deepEqual(r.saved,[])});
test('settings reject stale revision',()=>{const r=run({settings:{...settings(),revision:'0'.repeat(64)}});assert.equal(r.status,409);assert.deepEqual(r.saved,[])});
test('settings reject invalid values',()=>{for(const change of [{timezone:'Mars/Olympus'},{primaryDns:'https://user:pass@host'},{displayOrder:-1},{randomDns:'file:///tmp/a'}]){const r=run({settings:{...settings(),...change}});assert.equal(r.status,400);assert.deepEqual(r.saved,[])}});
test('settings reject denied license',()=>{const r=run({deny:true,settings:settings()});assert.equal(r.status,403);assert.deepEqual(r.saved,[])});

const profile = () => ({panelId:pa,revision:run().body.data[0].configuration.revision,maxClientConnections:5,maxServerClients:100,templateLanguage:'pt-BR',trialTemplate:'Teste\nValido'});
test('profile updates only assigned configuration',()=>{const r=run({profile:profile()});assert.equal(r.status,200);assert.deepEqual(r.saved,[[5,100,'pt-BR','Teste\nValido']])});
test('profile rejects foreign server',()=>{const r=run({profile:{...profile(),panelId:pb}});assert.equal(r.status,403);assert.deepEqual(r.saved,[])});
test('profile rejects stale revision',()=>{const r=run({profile:{...profile(),revision:'0'.repeat(64)}});assert.equal(r.status,409);assert.deepEqual(r.saved,[])});
test('profile rejects invalid settings',()=>{for(const change of [{maxClientConnections:-1},{maxServerClients:100000001},{maxClientConnections:1.5},{templateLanguage:'<script>'},{trialTemplate:'x'.repeat(20001)}]){const r=run({profile:{...profile(),...change}});assert.equal(r.status,400);assert.deepEqual(r.saved,[])}});
test('profile rejects denied license',()=>{const r=run({deny:true,profile:profile()});assert.equal(r.status,403);assert.deepEqual(r.saved,[])});
