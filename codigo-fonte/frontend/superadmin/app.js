// Superadmin independente. Conteúdo remoto entra no DOM exclusivamente como texto ou valor.
const root = document.querySelector('#root')
const h = (tag, props={}, ...children) => {
  const e = document.createElement(tag)
  for (const [key,val] of Object.entries(props)) {
    if (val == null || val === false) continue
    if (key.startsWith('on')) e.addEventListener(key.slice(2), val)
    else e.setAttribute(key, val === true ? '' : String(val))
  }
  e.append(...children.flat(Infinity).filter(v=>v!==null && v!==undefined && v!==false))
  return e
}
const box=(cls,...c)=>h('div',{class:cls},...c)
const stack=(...c)=>box('stack',...c), tight=(...c)=>box('stack tight',...c)
const row=(...c)=>box('row',...c), between=(...c)=>box('between',...c)
const p=t=>h('p',{},t), small=t=>h('small',{},t), strong=t=>h('strong',{},t)
const note=t=>box('note',t), empty=t=>box('empty',t), title=t=>h('h2',{},t)
const panel=(...c)=>h('section',{class:'panel'},...c)
const badge=(t,cls='')=>h('span',{class:'badge '+cls},t)
const money=n=>n==null?'Indisponível':(n/100).toLocaleString('pt-BR',{style:'currency',currency:'BRL'})
const fmt=n=>n==null?'Indisponível':Number(n).toLocaleString('pt-BR')
const zone='America/Sao_Paulo'
function date(t) {
  if(t==null)return 'Indisponível'
  const d=new Date(typeof t==='number'?t*1000:t)
  return Number.isFinite(+d)?d.toLocaleString('pt-BR',{timeZone:zone,dateStyle:'short',timeStyle:'short'}):'Indisponível'
}
const icons={
 logo:'M3 9 12 4l9 5-9 5-9-5Zm0 5 9 5 9-5',
 menu:'M3 5h18M3 12h18M3 19h18', close:'m6 6 12 12M6 18 18 6',
 home:'M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z',
 building:'M4 21V4h11v17M15 10h5v11M2 21h20M8 8h3M8 12h3M8 16h3',
 card:'M3 5h18v14H3zM3 10h18M6 15h4',
 settings:'M3 7h7m4 0h7M3 17h3m4 0h11M10 4h4v6h-4zM6 14h4v6H6z',
 plug:'M9 3v5m6-5v5M6 8h12v3a6 6 0 0 1-12 0V8Zm6 9v4',
 bell:'M4 17h16l-2-3V9a6 6 0 0 0-12 0v5l-2 3Zm6 3q2 2 4 0',
 chat:'M3 4h18v13H9l-6 4V4Zm4 5h10M7 13h6',
 upload:'M12 16V3m-5 5 5-5 5 5M3 15v6h18v-6',
 audit:'M4 4h16v16H4zM8 9h8M8 13h8M8 17h4',
 shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5l-8-3Zm-4 10 3 3 5-6',
 theme:'M12 2a10 10 0 1 0 0 20 10 10 0 1 0 0-20Zm0 0v20a10 10 0 0 0 0-20Z',
 refresh:'M20 5v6h-6M4 19v-6h6M20 11a8 8 0 0 0-15-3M4 13a8 8 0 0 0 15 3',
 exit:'M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5', plus:'M12 4v16M4 12h16',
 clock:'M12 3a9 9 0 1 0 0 18 9 9 0 1 0 0-18Zm0 4v5l4 2',
 check:'m4 12 5 5L20 6', arrow:'M4 12h16m-6-6 6 6-6 6',
 lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3m-4 4v3'
}
function icon(name){
  const ns='http://www.w3.org/2000/svg',s=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path')
  for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':1.8,'stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':true}))s.setAttribute(k,v)
  path.setAttribute('d',icons[name]);s.append(path);return s
}
const btn=(label,fn,cls='',ic)=>h('button',{type:'button',class:cls,onclick:fn},ic&&icon(ic),label)
const iconBtn=(label,ic,fn)=>h('button',{type:'button',class:'icon',title:label,'aria-label':label,onclick:fn},icon(ic))
const brand=()=>box('brand',box('mark',icon('logo')),h('div',{},'Gestor XUI',small('Superadmin')))
try{document.documentElement.classList.toggle('light',localStorage.getItem('gestor-theme')==='light')}catch{}
const theme=()=>iconBtn('Alternar tema claro e escuro','theme',()=>{
  const light=document.documentElement.classList.toggle('light')
  try{localStorage.setItem('gestor-theme',light?'light':'dark')}catch{}
})
// A base do HTML identifica os arquivos da versão. A navegação e a API seguem o endereço do documento.
const mounted=location.pathname==='/gestor-admin/'
const routeHref=key=>location.pathname+'#'+key
const portalAddress=c=>mounted&&!data.settings.prefer_subdomains?location.origin+'/gestor-saas/empresa/'+encodeURIComponent(c.slug)+'/':c.hostname||c.slug
const link=(txt,route,cls='')=>h('a',{href:routeHref(route),class:'link '+cls},txt,icon('arrow'))
const field=(label,control,hint)=>h('label',{class:'field'},h('span',{},label),control,hint&&small(hint))
const input=(name,label,value='',attrs={},hint)=>field(label,h('input',{name,value:value??'',...attrs}),hint)
const text=(name,label,value='',required=false)=>field(label,h('textarea',{name,required,rows:4},value??''))
const number=(name,label,value,min,max,required=true,step=1)=>input(name,label,value,{type:'number',min,max,step,required,inputmode:step===1?'numeric':'decimal'})
const toggle=(name,label,yes)=>h('label',{class:'switch'},h('input',{type:'checkbox',name,role:'switch',checked:!!yes}),label)
const select=(name,label,options,value,required=false)=>field(label,h('select',{name,required},options.map(([v,l])=>h('option',{value:v,selected:v===value},l))))
const otp=(required=true)=>input('otp','Código do autenticador','',{autocomplete:'one-time-code',inputmode:'numeric',pattern:'[0-9]{6}',maxlength:6,required},required?'Digite os seis dígitos atuais.':'Opcional durante os cinco minutos após a verificação. Se solicitado, aguarde um novo código.')
const password=(fresh=false)=>input('password',fresh?'Nova senha':'Senha','',{type:'password',autocomplete:fresh?'new-password':'current-password',required:true})
const feedback=()=>box('feedback')
function tell(e,msg,kind='error'){
  e.className='feedback '+kind;e.setAttribute('role',kind==='error'?'alert':'status');e.textContent=msg
  if(msg && e.isConnected && e.getBoundingClientRect().top<0)e.scrollIntoView({block:'nearest'})
}
const role={owner:'Proprietário',operator:'Operador',viewer:'Leitura'}
const statusLabel={active:'Ativa',trial:'Em teste',expired:'Vencida',suspended:'Suspensa',open:'Aberto',closed:'Fechado',pending:'Pendente',uncertain:'Incerto',review:'Em revisão',creating:'Em criação',paid:'Pago',cancelled:'Cancelado',failed:'Falhou',approved:'Aprovado'}
const status=s=>badge(statusLabel[s]??s,({active:'good',trial:'warn',expired:'bad',suspended:'bad',open:'warn',paid:'good',approved:'good'})[s]||'')
let me=null, data=null, rev=0, notice, content, stamp, currentRoute, busy=false
const owner=()=>me?.role==='owner', edit=()=>owner()||me?.role==='operator'
class ApiError extends Error {constructor(message,status){super(message);this.status=status}}
async function api(action,body={},requestId='',digest=''){
  const binary=body instanceof Blob
  const headers={'Content-Type':binary?'application/octet-stream':'application/json'}
  if(me?.csrf)headers['X-CSRF']=me.csrf
  if(requestId)headers['X-Request-ID']=requestId
  if(digest)headers['X-Package-SHA256']=digest
  let res,result
  try {
    res=await fetch(new URL('api/'+action,location.href),{method:'POST',headers,body:binary?body:JSON.stringify(body),credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store'})
    result=await res.json()
  } catch {throw new ApiError('Resposta indisponível. Atualize os dados e confira o histórico antes de repetir uma operação.',0)}
  if(!res.ok || result.error){
    if(res.status===401 && me && action!=='auth.reauth')login('Sessão encerrada. Entre novamente.')
    throw new ApiError(typeof result.error==='string'?result.error:'A operação não foi confirmada.',res.status)
  }
  return result
}
function formRun(form,message,fn){
  form.addEventListener('submit',async event=>{
    event.preventDefault()
    if(form.hasAttribute('aria-busy')||form.dataset.unconfirmed)return
    const values=Object.fromEntries(new FormData(form))
    const controls=[...form.elements].filter(el=>!el.disabled)
    form.setAttribute('aria-busy','true');controls.forEach(el=>el.disabled=true)
    tell(message,'Aguarde a confirmação do servidor…','progress')
    try {await fn(values,form,message)}
    catch(e){
      if((e.status===0||e.status>=500) && form.closest('dialog,main') && !form.closest('dialog')?.querySelector('[name=password]')){
        form.dataset.unconfirmed='1'
        tell(message,e.message+' A resposta é inconclusiva. Consulte o histórico e atualize a seção antes de decidir se deve repetir.')
      }else tell(message,e.message)
    }finally{
      form.removeAttribute('aria-busy')
      controls.forEach(el=>el.disabled=!!form.dataset.unconfirmed && el.type==='submit')
    }
  })
  return form
}
function modal(heading,fields,save,fn,cancelled=()=>{},danger=false){
  const id='dlg-'+crypto.randomUUID(),dialog=h('dialog',{'aria-labelledby':id}),message=feedback()
  let settled=false
  const close=()=>{if(!form.hasAttribute('aria-busy'))dialog.close()}
  const form=h('form',{class:'form'},between(h('h2',{id},heading),iconBtn('Fechar','close',close)),fields,message,
    box('row end actions',btn(save?'Cancelar':'Fechar',close),save&&h('button',{class:danger?'danger':'primary',type:'submit'},save)))
  formRun(form,message,async (v,f)=>{
    if(!save)return
    const done=await fn(v,f)
    settled=true;dialog.close();if(typeof done==='function')await done()
  })
  dialog.addEventListener('cancel',e=>{if(form.hasAttribute('aria-busy'))e.preventDefault()})
  dialog.addEventListener('close',()=>{dialog.remove();if(!settled)cancelled()})
  dialog.append(form);document.body.append(dialog);dialog.showModal()
  return dialog
}
function reauth(){
  return new Promise((resolve,reject)=>modal('Confirme sua identidade',[password(),otp(false)],'Reautenticar',async v=>{
    me=await api('auth.reauth',v,crypto.randomUUID());return ()=>resolve()
  },()=>reject(new Error('Operação cancelada.'))))
}
async function write(action,body,digest=''){
  const id=crypto.randomUUID()
  try{return await api(action,body,id,digest)}
  catch(e){if(e.status!==428)throw e}
  await reauth()
  return api(action,body,id,digest)
}
async function change(action,body,message,digest='',expectedVersion=''){
  if(busy)throw new Error('Aguarde a operação em andamento.')
  busy=true
  try{
    const result=await write(action,body,digest)
    return async ()=>{
      if(action==='auth.revoke' && body.id===currentSession){login('Sessão encerrada.');return}
      if(action==='upgrade.restore'){
        if(!result.isolated){tell(notice,'O isolamento da cópia não foi confirmado. Confira o histórico.');return}
        message='Ensaio da versão '+result.version+' em cópia isolada. '+(result.control_copy?'Banco administrativo incluído.':'Sem cópia do banco administrativo.')+' Os dados ativos foram preservados.'
      }
      if(action==='upgrade.backup'&&result.backups?.length)message='Backup registrado. Confira a cópia '+result.backups[0]+' em Backups.'
      if(action==='tenant.invite'){
        if(result.sent!==true||!Number.isFinite(result.expires_at)){
          tell(notice,'O envio do convite não foi confirmado. Confira a auditoria antes de repetir.');return
        }
        message='Convite aceito pelo serviço de e-mail. Expira em '+date(result.expires_at)+' (Brasília). O vínculo depende da ativação pelo titular.'
      }
      /* BEGIN v0.2.1 */
      if(action==='upgrade.public_publish'||action==='upgrade.public_rollback'){
        message='Operação processada. Confira a situação da pasta pública e o histórico.'
      }
      /* END v0.2.1 */
      if(action==='payment.reconcile')message='Consulta processada. Situação do pedido • '+(statusLabel[result.status]||result.status||'Consulte a tabela')
      if(action.startsWith('upgrade.') && result.pending){await load();tell(notice,'Há uma operação pendente. Confira o histórico e a recuperação.');return}
      if(expectedVersion&&(result.version!==expectedVersion||(digest&&result.sha256!==digest))){
        await load()
        tell(notice,'A resposta não confirmou a versão solicitada. Confira a versão ativa, o histórico e a recuperação antes de repetir.')
        return
      }
      await load(message)
    }
  }finally{busy=false}
}
function confirmAction(heading,explanation,action,body,message,digest='',danger=false){
  modal(heading,p(explanation),'Confirmar',()=>change(action,body,message,digest),undefined,danger)
}
function login(info=''){
  ++rev;me=null;data=null;currentSession=null;orderView=null
  document.querySelectorAll('dialog').forEach(d=>d.close())
  const message=feedback(),code=otp(),form=h('form',{class:'form'},
    input('username','Usuário','',{required:true,autocomplete:'username',autocapitalize:'none',spellcheck:'false'}),
    password(),code,message,h('button',{type:'submit',class:'primary'},icon('lock'),'Entrar'))
  if(info)tell(message,info,'progress')
  async function refreshPolicy(){
    const policy=await api('auth.loginPolicy')
    const input=code.querySelector('input')
    if(policy.required===false){input.required=false;input.disabled=true;code.remove()}
    else {input.disabled=false;input.required=true;form.insertBefore(code,message)}
  }
  formRun(form,message,async v=>{
    try{me=await api('auth.login',v,crypto.randomUUID());shell()}
    catch(err){await refreshPolicy();throw err}
  })
  refreshPolicy().catch(()=>{}) // O formulário inicia exigindo o código.

  root.replaceChildren(box('login',panel(between(brand(),theme()),h('div',{},h('h1',{},'Acesso administrativo'),p('Entre com sua conta da administração global.')),form)))
}
const routes=[
 ['visao','Visão geral','home','Administração'],
 ['empresas','Empresas e licenças','building'],['planos','Planos e descontos','card'],['pedidos','Pedidos','audit'],['relatorios','Relatórios','audit'],
 ['configuracoes','Configurações','settings'],['integracoes','Integrações','plug'],
 ['avisos','Avisos e novidades','bell','Comunicação'],['suporte','Suporte','chat'],['conteudo','Central de conteúdo','card'],
 ['provisionamento','PocketBase','building','Operação'],['upgrades','Central de upgrades','upload'],['auditoria','Auditoria','audit'],['acesso','Usuários e sessões','shield']
]
let currentSession=null
function shell(){
  const nav=h('nav',{'aria-label':'Administração'},routes.filter(([k])=>!['conteudo','provisionamento'].includes(k)||owner()).map(([key,name,ic,group])=>[
    group&&box('eyebrow',group),h('a',{href:routeHref(key),onclick:()=>setOpen(false)},icon(ic),name)]))
  const exit=iconBtn('Sair','exit',async()=>{
    try{await api('auth.logout',{},crypto.randomUUID());login('Sessão encerrada.')}catch(e){tell(notice,e.message)}
  })
  const side=h('aside',{id:'nav',class:'side'},brand(),nav,box('identity',h('div',{},strong(me.username),small(role[me.role])),exit))
  const menu=iconBtn('Menu','menu',()=>setOpen(!side.classList.contains('open')))
  menu.classList.add('mobile');menu.setAttribute('aria-controls','nav')
  function setOpen(show){side.classList.toggle('open',show);menu.setAttribute('aria-expanded',String(show));if(show)nav.querySelector('a').focus()}
  setOpen(false)
  stamp=h('time',{});notice=feedback();content=stack()
  const top=box('between top',row(menu,box('eyebrow','Administração global')),row(stamp,iconBtn('Atualizar dados','refresh',()=>load()),theme()))
  const main=h('main',{id:'principal',class:'stack',tabindex:'-1'},notice,content)
  const skip=h('a',{class:'skip',href:routeHref('principal'),onclick:e=>{e.preventDefault();main.focus()}},'Ir ao conteúdo')
  root.replaceChildren(skip,box('shell',side,h('div',{},top,main)))
  load()
}
window.addEventListener('hashchange',()=>{if(me)load()})
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
async function load(message=''){
  if(!me)return
  const ticket=++rev
  const key=location.hash.slice(1)
  const route=routes.find(([r])=>r===key)??routes[0]
  if(route[0]!=='pedidos')orderView=null
  currentRoute=route[0];document.title=route[1]+' · Gestor XUI'
  document.querySelectorAll('nav a').forEach(a=>{if(a.hash==='#'+currentRoute)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current')})
  content.replaceChildren();stamp.textContent='';tell(notice,'Carregando…','progress')
  try{
    let node
    if(currentRoute==='upgrades'){
      const result=await api('upgrade.status');if(ticket!==rev)return
      node=upgrades(result)
    }else if(currentRoute==='acesso'){
      const result=await api('auth.sessions');if(ticket!==rev)return
      node=access(result)
    }else{
      const result=await api('saas.read');if(ticket!==rev)return
      data=result
      if(currentRoute==='provisionamento'){
        if(!owner())node=empty('Acesso restrito ao proprietário.')
        else {
          const queue=await api('pb.status');if(ticket!==rev)return
          node=provisioning(queue)
        }
      }else if(currentRoute==='auditoria'){
        const audit=await api('auth.audit');if(ticket!==rev)return
        node=audits(audit.events)
      }else node=({visao:overview,empresas:companies,planos:plans,pedidos:orders,relatorios:reports,configuracoes:settings,integracoes:integrations,avisos:posts,suporte:tickets,conteudo:contentPage})[currentRoute]()
    }
    content.replaceChildren(box('stack page',node))
    stamp.textContent='Brasília · '+date(Date.now()/1000)
    tell(notice,message,'success')
  }catch(e){if(ticket===rev){tell(notice,(message?message+' ':'')+'Não foi possível carregar a seção. '+e.message);content.replaceChildren(btn('Tentar leitura novamente',()=>load()))}}
}
function head(name,description,...actions){
  return box('between head',h('div',{},h('h1',{},name),p(description)),row(...actions))
}
function table(headers,rows,blank='Nenhum registro.'){
  if(!rows.length)return empty(blank)
  const filter=input('filter','Pesquisar','',{type:'search',placeholder:'Filtrar registros'})
  const controls=box('filters',filter),body=h('tbody'),summary=small(''),pager=between(summary)
  let q='',page=0
  const prev=btn('Anterior',()=>{page--;draw()}),next=btn('Próxima',()=>{page++;draw()})
  const values=rows.map(c=>h('tr',{},c.map(v=>h('td',{},v??'—'))))
  const normalized=s=>s.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g,'')
  function draw(){
    const shown=values.filter(tr=>normalized(tr.textContent).includes(q))
    const start=page*20
    body.replaceChildren(...shown.slice(start,start+20))
    if(!shown.length)body.append(h('tr',{},h('td',{colspan:headers.length},'Nenhum resultado para este filtro.')))
    summary.textContent=shown.length?(start+1)+'–'+Math.min(start+20,shown.length)+' de '+shown.length:'Sem resultados'
    prev.disabled=page<=0;next.disabled=start+20>=shown.length
    pager.hidden=shown.length<=20
  }
  filter.querySelector('input').oninput=e=>{q=normalized(e.target.value.trim());page=0;draw()}
  pager.append(row(prev,next));draw()
  const wrap=box('scroller',h('table',{},h('thead',{},h('tr',{},headers.map(k=>h('th',{scope:'col'},k)))),body))
  wrap.tabIndex=0;wrap.setAttribute('aria-label','Tabela com rolagem horizontal');wrap.setAttribute('role','region')
  const result=stack(wrap,pager)
  result.enableFilter=(label='Pesquisar')=>{filter.firstChild.textContent=label;result.prepend(controls)}
  return result
}
const searchable=(...args)=>{const t=table(...args);t.enableFilter?.();return t}
const company=id=>id?(data.companies.find(c=>c.id===id)?.name??'Empresa indisponível'):'Global'
const companiesOptions=(global=true)=>[...(global?[['','Global']]:[['','Selecione uma empresa']]),...data.companies.map(c=>[c.id,c.name+' · '+c.slug])]
const planName=id=>data.plans.find(p=>p.id===id)?.name??'Indisponível'
function metric(name,value,ic){return box('panel metric',between(small(name),box('symbol',icon(ic))),strong(value))}
function overview(){
  const m=data.metrics,companies=data.companies
  const due=companies.filter(c=>['active','trial'].includes(c.status)&&c.expires_at*1000>=Date.now()&&c.expires_at*1000<=Date.now()+7*86400000).sort((a,b)=>a.expires_at-b.expires_at)
  return [head('Visão geral','Empresas registradas nesta central. Horários de Brasília.',link('Ver licenças','empresas','primary')),
    box('metrics',metric('Empresas',fmt(companies.length),'building'),metric('Ativas',fmt(m.active),'check'),metric('Em teste',fmt(m.trial),'clock'),metric('Tickets abertos',fmt(m.open_tickets),'chat')),
    box('pair',panel(title('Distribuição das licenças'),['active','trial','expired','suspended'].map(k=>tight(between(status(k),strong(fmt(m[k]))),h('progress',{class:'meter',max:companies.length||1,value:m[k]??0,'aria-label':statusLabel[k]})))),
      panel(title('Vencimentos nos próximos 7 dias'),box('value',fmt(m.due_7d)),due.length?due.slice(0,5).map(c=>between(strong(c.name),small(date(c.expires_at)))):empty('Nenhuma licença ativa ou de teste a vencer no período.'),link('Gerenciar empresas','empresas'))),
    box('pair',panel(title('Receita SaaS recebida'),box('value',money(m.revenue_cents)),small('Somente pagamentos confirmados em produção.'),small('Homologação, fora da receita • '+money(m.sandbox_cents))),panel(title('Assistente do portal'),box('value',fmt(m.ai_usage)),small('Solicitações reservadas no mês atual, pelo horário de São Paulo.'))),
    panel(title('Uso mensal de IA por empresa'),note('Medição parcial do chat de texto do portal. A contagem inclui solicitações reservadas, mesmo quando não houve resposta. Os tokens somam apenas os valores informados pelos provedores. Outros motores e canais do Gestor ficam fora desta medição.'),
      data.ai_companies==null?empty('Medição por empresa indisponível.'):searchable(['Empresa','Solicitações reservadas','Sem resposta confirmada','Tokens informados','Solicitações com contagem de tokens'],data.ai_companies.map(a=>[company(a.company_id),fmt(a.requests),fmt(a.uncertain),fmt(a.tokens),fmt(a.tokens_reported)]),'Nenhuma medição registrada neste mês.'))]
}
function invite(c){
  modal('Convidar titular',[
    p('Confira a empresa e o destinatário antes de enviar o convite pelo SMTP global. Quem concluir a ativação terá acesso de titular ao portal desta empresa.'),
    tight(strong(c.name),p(c.email)),
    note('O novo envio invalida o convite anterior. Para corrigir o endereço, cancele e edite o cadastro antes do envio. A ação de revogar sessões também invalida convites pendentes.')
  ],'Confirmar envio',()=>change('tenant.invite',{company_id:c.id},''))
}

/* BEGIN v0.2.1 */
function licenseSummary(companies){
  // A exportação contém apenas rótulos fixos e totais. Exclui o termo pesquisado.
  const categories=[['active','Ativas'],['trial','Em teste'],['expired','Vencidas'],['suspended','Suspensas']]
  const groups=categories.map(([key,label])=>{
    const subset=companies.filter(c=>c.status===key)
    return [label,subset.length,subset.filter(c=>c.has_owner===true).length,subset.filter(c=>c.has_owner===false).length]
  })
  const total=['Total',...([1,2,3].map(i=>groups.reduce((sum,r)=>sum+r[i],0)))]
  function download(){
    const rows=[['Situação','Empresas','Com titular','Sem titular'],...groups,total]
    const csv='\uFEFF'+rows.map(r=>r.join(';')).join('\r\n')+'\r\n'
    const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
    const a=h('a',{href:url,download:'resumo-licencas.csv'})
    document.body.append(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  }
  const save=btn('Exportar resumo CSV',download)
  save.disabled=!companies.length
  return tight(between(title('Resumo da seleção'),save),
    row(badge(fmt(total[1])+' empresas'),...groups.map(([name,n])=>badge(name+' · '+fmt(n)))),
    small('O CSV reúne os totais por situação e vínculo de titular de todas as páginas filtradas. Não inclui nomes, endereços nem identificadores.'))
}
/* END v0.2.1 */

// Datas civis inclusivas. O navegador do administrador pode estar em outro fuso.
const dayFormat=new Intl.DateTimeFormat('pt-BR',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'})
function brasiliaDay(value){
  const d=new Date(typeof value==='number'?value*1000:value)
  if(value==null||!Number.isFinite(+d))return ''
  const parts=Object.fromEntries(dayFormat.formatToParts(d).map(({type,value})=>[type,value]))
  return [parts.year,parts.month,parts.day].join('-')
}
function offsetDay(day,amount){
  const d=new Date(day+'T12:00:00Z')
  d.setUTCDate(d.getUTCDate()+amount)
  return d.toISOString().slice(0,10)
}
const control=label=>label.querySelector('input,select')
const valueOfField=label=>control(label).value
function dateWindow(name,label,direction,draw){
  const start=input(name+'_from',label+' de','',{type:'date',max:'9999-12-31'})
  const end=input(name+'_to',label+' até','',{type:'date',max:'9999-12-31'})
  const a=control(start),b=control(end)
  function apply(days){
    const today=brasiliaDay(new Date())
    a.value=days?offsetDay(today,Math.min(0,direction*(days-1))):''
    b.value=days?offsetDay(today,Math.max(0,direction*(days-1))):''
    draw()
  }
  function valid(output){
    const problem=(!a.validity.valid||!b.validity.valid)?'Preencha datas válidas.':
      (a.value&&b.value&&a.value>b.value)?'A data inicial deve ser anterior ou igual à final.':''
    for(const f of [a,b])f.setAttribute('aria-invalid',String(!!problem))
    if(problem)output.replaceChildren(h('div',{class:'note',role:'alert'},problem))
    return !problem
  }
  function includes(t){
    if(!a.value&&!b.value)return true
    const day=brasiliaDay(t)
    return !!day&&(!a.value||day>=a.value)&&(!b.value||day<=b.value)
  }
  a.oninput=b.oninput=draw
  const prefix=direction>0?'Próximos ':'Últimos '
  return {start,end,valid,includes,shortcuts:row(btn('Hoje',()=>apply(1)),
    ...[7,30].map(n=>btn(prefix+n+' dias',()=>apply(n))),btn('Todo o período',()=>apply(0))),
    hint:small('Datas inclusivas pelo horário de Brasília. Os atalhos de 7 e 30 dias incluem hoje. Deixe uma data vazia para manter esse lado do intervalo em aberto.')}
}
function companies(){
  const create=btn('Cadastrar empresa',()=>companyForm(),'primary','plus')
  const ready=data.plans.some(p=>p.active)
  const statusFilter=select('status','Situação',[['','Todas'],...['active','trial','expired','suspended'].map(k=>[k,statusLabel[k]])],'')
  const query=input('filter','Pesquisar','',{type:'search',placeholder:'Empresa, domínio, plano ou situação'})
  const list=stack()
  const period=dateWindow('expiry','Vencimento',1,draw)
  const plan=select('license_plan','Plano',[['','Todos'],...data.plans.map(p=>[p.id,p.name])],'')
  const holder=select('license_holder','Titular do portal',[['','Todos'],['true','Vinculado'],['false','Sem titular']],'')
  const order=select('license_sort','Ordenar por',[['','Cadastros mais recentes'],['asc','Vencimento crescente'],['desc','Vencimento decrescente']],'')
  const norm=s=>s.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/[\u0300-\u036f]/g,'')
  const ownerLabel=c=>c.has_owner===true?'Vinculado':c.has_owner===false?'Sem titular':'Indisponível'
  function draw(){
    if(!period.valid(list))return
    const selected=valueOfField(statusFilter),selectedPlan=valueOfField(plan),selectedHolder=valueOfField(holder)
    const q=norm(query.querySelector('input').value.trim())
    const visible=data.companies.filter(c=>(!selected||c.status===selected)&&(!selectedPlan||c.plan_id===selectedPlan)&&
      (!selectedHolder||String(c.has_owner)===selectedHolder)&&period.includes(c.expires_at)&&norm([
      c.name,portalAddress(c),c.hostname,c.slug,c.custom_domain,planName(c.plan_id),statusLabel[c.status],date(c.expires_at),ownerLabel(c)
    ].join(' ')).includes(q))
    const sort=valueOfField(order)
    if(sort)visible.sort((a,b)=>(a.expires_at-b.expires_at)*(sort==='asc'?1:-1))
    list.replaceChildren(
      /* BEGIN v0.2.1 */
      licenseSummary(visible),
      /* END v0.2.1 */
      table(['Empresa','Plano','Situação','Vencimento','Titular do portal','Ações'],visible.map(c=>[
        h('div',{},strong(c.name),small(portalAddress(c))),planName(c.plan_id),status(c.status),date(c.expires_at),
        tight(badge(ownerLabel(c),c.has_owner?'good':''),owner()&&c.has_owner===false&&btn('Enviar convite',()=>invite(c))),
        row(btn('Detalhes',()=>companyDetails(c)),edit()&&btn('Editar',()=>companyForm(c)),edit()&&btn('Licença',()=>licenseForm(c)))
      ]),'Nenhuma empresa nesta seleção.'))
  }
  for(const field of [statusFilter,plan,holder,order])field.onchange=draw
  query.oninput=draw
  const reset=btn('Limpar filtros',()=>{
    for(const f of [query,statusFilter,plan,holder,order,period.start,period.end])control(f).value=''
    draw()
  })
  draw()
  return [head('Empresas e licenças','Cadastre empresas e controle a validade de cada licença.',owner()&&link('Ver PocketBase','provisionamento'),edit()&&ready&&create),
    !ready&&note('Ative um plano para cadastrar empresas.'),!ready&&edit()&&link('Ver planos','planos'),
    panel(between(title('Vigência das licenças'),reset),
      p('Consulte a data de vencimento registrada e a situação atual de cada licença. A seleção também se aplica ao resumo CSV.'),
      box('filters',query,statusFilter,plan,holder),box('filters',period.start,period.end,order),period.shortcuts,period.hint,list)]
}

function provisioning(queue){
  if(typeof queue.enabled!=='boolean'||!queue.counts||!Array.isArray(queue.items))throw new Error('Fila de provisionamento indisponível.')
  const labels={pending:'Pendente',synced:'Sincronizada',error:'Falha'}
  const colors={pending:'warn',synced:'good',error:'bad'}
  const entries=new Map(queue.items.map(item=>[item.company_id,item]))
  function reconcile(c){
    confirmAction('Reabrir sincronização', 'Solicitar uma nova conferência do cadastro de '+c.name+' no PocketBase? O serviço processará a fila separadamente. Acompanhe a situação após atualizar os dados.',
      'pb.reconcile',{company_id:c.id},'Solicitação registrada na fila. Atualize a consulta para acompanhar a sincronização.')
  }
  const rows=data.companies.map(c=>{
    const item=entries.get(c.id)
    const state=badge(labels[item?.state]||(c.has_owner?'Sem registro':'Sem titular'),colors[item?.state]||'')
    return [tight(strong(c.name),small(portalAddress(c))),state,
      item?fmt(item.revision):'—',item?fmt(item.attempts):'—',
      item?date(item.updated_at):'—',item?.error||'—',!item?'—':queue.enabled?btn('Reabrir fila',()=>reconcile(c)):'Processamento desabilitado']
  })
  return [head('Provisionamento PocketBase','Acompanhe a sincronização do cadastro dos titulares e das licenças.',
      btn('Atualizar fila',()=>load(),'','refresh')),
    panel(between(title('Processamento da fila'),badge(queue.enabled?'Habilitado':'Desabilitado',queue.enabled?'good':'warn')),
      queue.config_error&&p(queue.config_error),note(queue.enabled?'A configuração habilitada não comprova que o serviço está em execução. Consulte a situação e a última atualização de cada empresa.':'O processamento está desabilitado. A reabertura da fila ficará disponível quando o serviço for habilitado.')),
    box('grid',metric('Pendentes',fmt(queue.counts.pending),'clock'),metric('Sincronizadas',fmt(queue.counts.synced),'check'),metric('Falhas',fmt(queue.counts.error),'audit')),
    panel(title('Situação por empresa'),small('A empresa entra na fila após a ativação do titular. Os totais refletem a última consulta. Horários de Brasília.'),
      searchable(['Empresa','Situação','Revisão','Tentativas','Atualização','Último erro','Ação'],rows,'Nenhuma empresa cadastrada.'))]
}
function companyDetails(c){
  const events=data.events.filter(e=>e.id===c.id)
  modal(c.name,[p(c.email),status(c.status),p('Plano • '+planName(c.plan_id)),p('Validade • '+date(c.expires_at)),
    p((mounted?'Portal da empresa • ':'Endereço reservado • ')+portalAddress(c)),p('Domínio próprio • '+(c.custom_domain||'Não informado')),
    c.custom_domain&&badge(c.domain_verified?'Verificado':'Verificação pendente',c.domain_verified?'good':'warn'),
    p('Marca • '+(c.brand||c.name)),title('Histórico recente'),table(['Quando','Ação','Motivo'],events.map(e=>[date(e.at),e.action,e.reason]))])
}
function companyForm(c={}){
  const plans=data.plans.filter(p=>p.active||p.id===c.plan_id).map(p=>[p.id,p.name])
  modal(c.id?'Editar empresa':'Cadastrar empresa',[
    box('fields',input('name','Empresa',c.name,{required:true}),input('email','E-mail',c.email,{type:'email',required:true}),select('plan_id','Plano',plans,c.plan_id,true),
      input('slug',mounted?'Identificador no endereço':'Subdomínio',c.slug,{readonly:c.has_owner},'Deixe em branco na criação para gerar automaticamente.')),
    !c.id&&toggle('trial','Iniciar em teste por '+data.settings.trial_hours+' horas',true),
    title('Identidade da empresa'),box('fields',input('brand','Marca',c.brand),input('color','Cor',c.color||'#047857',{type:'color'}),input('logo_url','Endereço HTTPS do logotipo',c.logo_url,{type:'url'}),input('custom_domain','Domínio próprio',c.custom_domain)),
    note(mounted&&!data.settings.prefer_subdomains?'O portal usa o endereço '+location.origin+'/gestor-saas/empresa/ seguido do identificador e uma barra final. O cadastro de domínio próprio requer publicação separada.':'O cadastro reserva o nome e registra a licença. DNS, certificado e provisionamento no PocketBase exigem validação separada. O subdomínio de uma empresa vinculada ao portal pode estar bloqueado.')
  ],c.id?'Salvar empresa':'Cadastrar empresa',v=>change('saas.company',{...v,...(c.id?{id:c.id}:{trial:!!v.trial})},'Cadastro da empresa salvo.'))
}
function licenseForm(c){
  const op=select('op','Operação',[['renew','Renovar'],['suspend','Suspender'],['activate','Ativar'],['expire','Definir vencimento'],['revoke','Revogar sessões locais da empresa']],'renew')
  const detail=stack()
  function update(){
    const k=op.querySelector('select').value
    detail.replaceChildren(...({
      renew:[number('days','Prazo em dias',30,1,3660),note('A renovação converte o teste em licença paga e remove a suspensão. Não registra recebimento.')],
      expire:[input('until','Data de vencimento em Brasília','',{type:'date',required:true}),note('A licença paga vence no fim do dia informado.')],
      suspend:[note('A licença ficará suspensa nesta central.')],activate:[note('A ativação respeita as regras de vencimento da licença.')],
      revoke:[note('A revogação invalida convites pendentes e afeta os serviços que consultam a versão da sessão da empresa. Não encerra sessões independentes no XUI.')]
    })[k])
  }
  op.onchange=update;update()
  modal('Licença · '+c.name,[row(status(c.status),small(date(c.expires_at))),op,detail,input('reason','Motivo','',{required:true})],'Aplicar alteração',v=>{
    const payload={id:c.id,op:v.op,reason:v.reason}
    if(v.op==='renew')payload.days=Number(v.days)
    if(v.op==='expire')payload.expires_at=Math.floor(Date.parse(v.until+'T23:59:59-03:00')/1000)
    return change('saas.license',payload,'Operação de licença registrada.')
  })
}
function plans(){
  return [head('Planos e descontos','Defina preços em reais, duração, limites e recursos.',edit()&&btn('Novo plano',()=>planForm(),'primary','plus')),
    panel(searchable(['Plano','Preço base','Desconto','Preço final','Prazo','Situação','Detalhes'],data.plans.map(a=>[
      strong(a.name),money(a.amount_cents),a.discount_active?a.discount_percent+'%':'Desligado',money(a.final_cents),a.duration_days+' dias',
      badge(a.active?'Ativo':'Inativo',a.active?'good':''),btn(edit()?'Editar plano':'Ver plano',()=>planForm(a))]),'Nenhum plano cadastrado.'))]
}
function planForm(a={}){
  const fields=box('fields',input('name','Nome',a.name,{required:true}),number('amount','Preço em R$',a.amount_cents==null?'':(a.amount_cents/100).toFixed(2),1,undefined,true,'0.01'),
    number('duration_days','Duração em dias',a.duration_days??30,1,3660),number('discount_percent','Desconto em %',a.discount_percent??0,0,50),
    toggle('active','Plano ativo',a.active??true),toggle('discount_active','Aplicar desconto',a.discount_active),
    number('client_limit','Limite de clientes',a.client_limit,0,undefined,false),number('ai_limit','Solicitações mensais do assistente do portal',a.ai_limit,0,undefined,false))
  const dialog=modal(a.id?'Plano · '+a.name:'Novo plano',[fields,text('description','Descrição',a.description),text('features','Recursos, um por linha',(a.features||[]).join('\n')),small('No chat de texto do portal, o limite conta solicitações reservadas por mês em São Paulo. Deixe vazio para uso sem limite mensal ou informe zero para bloquear o chat.')],edit()?'Salvar plano':null,v=>{
    const {amount,...body}=v
    Object.assign(body,{amount_cents:Math.round(Number(amount)*100),duration_days:Number(v.duration_days),discount_percent:Number(v.discount_percent),active:!!v.active,discount_active:!!v.discount_active,
      ai_limit:v.ai_limit===''?null:Number(v.ai_limit),client_limit:v.client_limit===''?null:Number(v.client_limit),features:v.features.split('\n').map(x=>x.trim()).filter(Boolean)})
    if(a.id)body.id=a.id
    return change('saas.plan',body,'Plano salvo.')
  })
  if(!edit())dialog.querySelectorAll('input,textarea').forEach(el=>el.disabled=true)
}
function reports(){
  const choices=[['ai','Consumo de IA']]
  if(Array.isArray(data.ai_history_providers))choices.push(['ai_history','Histórico mensal de IA'])
  choices.push(['orders','Pedidos por empresa'])
  const kind=select('report','Relatório',choices,'ai')
  const tenant=select('report_company','Empresa',[['','Todas'],...companiesOptions(false).slice(1)],'')
  const selected=id=>!valueOfField(tenant)||valueOfField(tenant)===id
  const companyNames=new Map(data.companies.map(c=>[c.id,c]))
  function identity(id){
    const c=companyNames.get(id)
    return c?tight(strong(c.name),small(c.slug)):small('Cadastro indisponível')
  }
  const view=stack()
  function switchReport(){
    const report=valueOfField(kind)
    const page=report==='ai'?aiReport(selected,identity):report==='ai_history'?aiHistoryReport(tenant,identity):orderReport(tenant,identity)
    tenant.onchange=page.draw
    view.replaceChildren(page.node)
    page.draw()
  }
  kind.onchange=switchReport
  switchReport()
  return [head('Relatórios','Os totais incluem todas as páginas da seleção. Atualize os dados para consultar mudanças nos cadastros.',link('Ver licenças','empresas')),
    panel(box('filters',kind,tenant)),view]
}

function aiHistoryReport(tenant,identity){
  const states={answered:'Respondida',reserved:'Reservada',uncertain:'Resultado incerto'}
  const name=id=>id==='unknown'?'Não identificado':providerName(id)
  const provider=select('history_provider','Provedor',[['','Todos'],...[...data.ai_history_providers,'unknown'].map(id=>[id,name(id)])],'')
  const state=select('history_status','Situação da reserva',[['','Todas'],...Object.entries(states)],'')
  const coverage=select('history_coverage','Contagem de tokens',[['','Todas as reservas'],['reported','Com contagem'],['missing','Sem contagem']],'')
  const attrs={type:'month',min:'0001-01',max:'9999-12',placeholder:'AAAA-MM'}
  const start=input('history_start','Mês inicial','',attrs),end=input('history_end','Mês final','',attrs)
  const output=stack()
  const month=value=>value.slice(5)+'/'+value.slice(0,4)
  const ratio=r=>fmt(r.tokens_reported)+' de '+fmt(r.requests)
  const amount=r=>r.tokens_reported?fmt(r.tokens):'Indisponível'
  const reservations=n=>fmt(n)+(n===1?' reserva':' reservas')
  const coverageLabel=r=>!r.tokens_reported?'Sem contagem':r.tokens_reported===r.requests?'Completa':'Parcial'
  let sequence=0
  function range(current){
    control(start).value=control(end).value=current?brasiliaDay(new Date()).slice(0,7):''
    draw()
  }
  function timeline(result){
    const peak=Math.max(...result.monthly.map(m=>m.requests))
    return tight(h('h3',{},'Reservas por mês'),
      small('Até 12 meses recentes com registros na seleção. A maior barra representa '+reservations(peak)+'.'),
      result.monthly.map(m=>tight(
        between(strong(month(m.month)),small(reservations(m.requests)+' · Tokens informados '+amount(m)+' · Contagem em '+ratio(m))),
        h('progress',{class:'meter',max:peak,value:m.requests,'aria-label':'Reservas em '+month(m.month),'aria-valuetext':reservations(m.requests)}))))
  }
  function draw(){show(1)}
  async function show(page){
    const ticket=++sequence,a=valueOfField(start),b=valueOfField(end)
    const valid=field=>control(field).validity.valid&&(!valueOfField(field)||/^(?!0000)\d{4}-(0[1-9]|1[0-2])$/.test(valueOfField(field)))
    const problem=(!valid(start)||!valid(end))?'Informe meses válidos no formato AAAA-MM.':a&&b&&a>b?'O mês inicial deve ser anterior ou igual ao final.':''
    for(const field of [start,end])control(field).setAttribute('aria-invalid',String(!!problem))
    if(problem){output.replaceChildren(h('p',{role:'alert'},problem));return}
    output.replaceChildren(h('p',{role:'status'},'Consultando o histórico de IA…'))
    try{
      const r=await api('saas.read',{report:'ai_history',company_id:valueOfField(tenant),provider:valueOfField(provider),
        status:valueOfField(state),coverage:valueOfField(coverage),start:a,end:b,page,limit:20})
      if(ticket!==sequence)return
      if(!r.available){output.replaceChildren(empty('A fonte de consumo de IA está indisponível.'));return}
      if(!r.requests){output.replaceChildren(empty('Nenhuma reserva registrada nesta seleção.'));return}
      const pages=Math.ceil(r.total_groups/r.limit)
      const before=btn('Página anterior',()=>show(Math.min(pages,r.page-1)))
      const next=btn('Próxima página',()=>show(r.page+1))
      before.disabled=r.page<=1;next.disabled=r.page>=pages
      output.replaceChildren(
        box('metrics',metric('Empresas com reservas',fmt(r.companies),'building'),metric('Reservas',fmt(r.requests),'chat'),
          metric('Tokens informados',amount(r),'audit'),metric('Reservas com contagem',ratio(r),'check')),
        row(badge('Respondidas · '+fmt(r.answered),'good'),badge('Reservadas · '+fmt(r.reserved)),badge('Resultado incerto · '+fmt(r.uncertain),'warn'),
          badge('Meses com registros · '+fmt(r.months))),
        r.tokens_reported<r.requests&&note('Sem contagem em '+reservations(r.requests-r.tokens_reported)+' da seleção. Somente os tokens informados entram na soma.'),
        timeline(r),h('h3',{},'Detalhamento por empresa e provedor'),
        table(['Mês','Empresa','Provedor','Situação','Reservas','Tokens informados','Reservas com contagem'],r.rows.map(g=>[
          month(g.month),identity(g.company),name(g.provider),badge(states[g.status],g.status==='answered'?'good':'warn'),fmt(g.requests),
          amount(g),tight(ratio(g),small(coverageLabel(g)))
        ]),'Esta página saiu da seleção. Volte à página anterior.'),
        (pages>1||r.page>pages)&&between(h('small',{role:'status'},'Página '+fmt(r.page)+' de '+fmt(pages)+' • '+fmt(r.total_groups)+' grupos'),row(before,next)))
    }catch(e){
      if(ticket===sequence)output.replaceChildren(h('p',{role:'alert'},'Histórico indisponível. '+e.message),btn('Consultar novamente',()=>show(page)))
    }
  }
  for(const field of [provider,state,coverage])field.onchange=draw
  for(const field of [start,end])control(field).oninput=draw
  return {draw,node:panel(title('Histórico mensal de IA'),
    note('Apenas o chat de texto do portal. Cada solicitação reservada conta na cota do mês de Brasília. Uma reserva pode continuar sem resposta confirmada. Até um resultado incerto pode ter tokens informados.'),
    small('O histórico não registra o ambiente. Produção e homologação podem estar juntas. Os tokens de provedores diferentes usam critérios próprios. A soma não mede custo nem permite recuperar a cota de planos anteriores.'),
    box('filters',provider,state,coverage,start,end),
    row(btn('Mês atual',()=>range(true)),btn('Todo o período',()=>range(false)),btn('Atualizar histórico',draw,'','refresh')),output)}
}

function aiReport(selected,identity){
  if(!Array.isArray(data.ai_companies))return {node:empty('Medição por empresa indisponível.'),draw(){}}
  const scope=select('ai_scope','Mostrar empresas',[['','Todas'],['measured','Com medições'],['missing','Sem medições'],
    ['uncertain','Com solicitações sem resposta confirmada'],['partial','Com contagem de tokens incompleta'],
    ['full','Com cota atingida ou zerada'],['unlimited','Sem limite no plano']],'')
  const plans=new Map(data.plans.map(p=>[p.id,p]))
  const usage=new Map(data.ai_companies.map(a=>[a.company_id,a]))
  const rows=data.companies.map(c=>{
    const a=usage.get(c.id),plan=plans.get(c.plan_id),limit=plan?.ai_limit
    const full=limit===0||(Number.isInteger(limit)&&!!a&&a.requests>=limit)
    const matches={measured:!!a,missing:!a,uncertain:a?.uncertain>0,partial:!!a&&a.tokens_reported<a.requests,
      full,unlimited:limit===null}
    return {c,a,plan,limit,full,matches}
  }).sort((x,y)=>(y.a?.requests??-1)-(x.a?.requests??-1))
  const output=stack()
  function allowance({limit,a,full}){
    if(limit===null)return 'Sem limite no plano'
    if(!Number.isInteger(limit))return 'Indisponível'
    if(full)return tight(fmt(limit),badge(limit===0?'Cota zerada':'Cota atingida','warn'))
    return tight(fmt(limit),a&&small(fmt(limit-a.requests)+' restantes'))
  }
  function draw(){
    const filter=valueOfField(scope)
    const shown=rows.filter(r=>selected(r.c.id)&&(!filter||r.matches[filter]))
    const measured=shown.filter(r=>r.a)
    const sum=key=>measured.length?measured.reduce((n,r)=>n+r.a[key],0):null
    const counted=sum('tokens_reported'),reserved=sum('requests')
    output.replaceChildren(
      box('metrics',metric('Empresas com medição',fmt(measured.length)+' de '+fmt(shown.length),'building'),
        metric('Reservas',fmt(reserved),'chat'),metric('Sem resposta confirmada',fmt(sum('uncertain')),'clock'),
        metric('Tokens informados',fmt(counted?sum('tokens'):null),'audit')),
      measured.length?small('Contagem de tokens disponível em '+fmt(counted)+' de '+fmt(reserved)+' reservas da seleção.'):small('Sem medições nesta seleção.'),
      table(['Empresa','Plano atual','Reservas','Cota mensal','Sem resposta confirmada','Tokens informados','Reservas com tokens informados'],shown.map(r=>[
        identity(r.c.id),r.plan?.name??'Indisponível',r.a?fmt(r.a.requests):badge('Sem medição'),allowance(r),
        fmt(r.a?.uncertain),fmt(r.a?.tokens),r.a?fmt(r.a.tokens_reported)+' de '+fmt(r.a.requests):'—'
      ]),'Nenhuma empresa nesta seleção.'))
  }
  scope.onchange=draw
  return {draw,node:panel(title('Assistente do portal · mês atual'),
    note('Somente o chat de texto do portal, no mês civil de Brasília. Cada reserva conta mesmo sem resposta confirmada. Os tokens cobrem apenas as contagens enviadas pelo provedor. Outros canais e motores ficam fora deste relatório.'),
    small('O saldo considera a cota do plano atual. O acesso também depende da licença e da configuração do serviço. Sem medição, o consumo permanece indisponível.'),
    box('filters',scope),output)}
}

// Compatibilidade com servidores anteriores, que só fornecem os 200 pedidos recentes.
function recentOrders(source,filters,period){
  const groups=new Map(),companies=new Set()
  const totals=Object.fromEntries(['live','sandbox','unknown'].map(k=>[k,{count:0,paid:0,cents:0}]))
  let count=0,paid=0
  for(const o of source){
    const mode=['live','sandbox'].includes(o.mode)?o.mode:'unknown'
    if((filters.company_id&&o.company_id!==filters.company_id)||(filters.mode&&mode!==filters.mode)||
      (filters.status&&o.status!==filters.status)||!period.includes(o.created_at))continue
    companies.add(o.company_id)
    const key=JSON.stringify([o.company_id,mode])
    if(!groups.has(key))groups.set(key,{company:o.company_id,mode,count:0,paid:0,cents:0,latest:o.created_at})
    const g=groups.get(key),total=totals[mode]
    count++;g.count++;total.count++
    if(o.status==='paid'){paid++;g.paid++;total.paid++;g.cents+=o.amount_cents;total.cents+=o.amount_cents}
    if(Date.parse(o.created_at)>Date.parse(g.latest))g.latest=o.created_at
  }
  const start=(filters.page-1)*filters.limit
  return {available:true,page:filters.page,limit:filters.limit,total_groups:groups.size,companies:companies.size,
    count,paid,totals,rows:[...groups.values()].slice(start,start+filters.limit)}
}

function orderReport(tenant,identity){
  const full=data.order_report===true,source=data.orders
  const unavailable=()=>empty('A fonte de pedidos ainda não está disponível.')
  if(!full&&!Array.isArray(source))return {node:unavailable(),draw(){}}
  const env=select('order_mode','Ambiente',[['','Todos'],['live','Produção'],['sandbox','Homologação'],['unknown','Não identificado']],'')
  const states=full?['creating','pending','uncertain','review','paid']:[...new Set(source.map(o=>o.status))].sort()
  const state=select('order_status','Situação atual',[['','Todas'],...states.map(k=>[k,statusLabel[k]??k])],'')
  const output=stack()
  const period=dateWindow('created','Criação',-1,draw)
  const modeLabel=m=>m==='live'?badge('Produção','good'):m==='sandbox'?badge('Homologação','warn'):badge('Não identificado','warn')
  let sequence=0
  function draw(){show(1)}
  async function show(page){
    const ticket=++sequence
    if(!period.valid(output))return
    const filters={report:'orders',company_id:valueOfField(tenant),mode:valueOfField(env),status:valueOfField(state),
      start:valueOfField(period.start),end:valueOfField(period.end),page,limit:20}
    output.replaceChildren(h('p',{role:'status'},'Consultando pedidos…'))
    try{
      const r=full?await api('saas.read',filters):recentOrders(source,filters,period)
      if(ticket!==sequence)return
      if(r.available!==true){output.replaceChildren(unavailable());return}
      const pages=Math.max(1,Math.ceil(r.total_groups/r.limit))
      const before=btn('Página anterior',()=>show(Math.max(1,Math.min(pages,r.page-1))))
      const next=btn('Próxima página',()=>show(r.page+1))
      before.disabled=r.page<=1;next.disabled=r.page>=pages
      const amount=(name,t)=>panel(small(name),box('value',t.count?money(t.cents):'Sem pedidos'),
        small(fmt(t.paid)+' pagos de '+fmt(t.count)+' pedidos'))
      output.replaceChildren(
        box('pair',amount('Pagos em produção',r.totals.live),amount('Pagos em homologação',r.totals.sandbox),
          r.totals.unknown.count>0&&amount('Pagos em ambiente não identificado',r.totals.unknown)),
        row(badge(fmt(r.count)+' pedidos'),badge(fmt(r.companies)+' empresas'),badge(fmt(r.paid)+' pagos')),
        table(['Empresa','Ambiente','Pedidos','Pagos','Valor dos pagos','Criação mais recente'],r.rows.map(g=>[
          identity(g.company),modeLabel(g.mode),fmt(g.count),fmt(g.paid),money(g.cents),date(g.latest)
        ]),r.page>pages?'Esta página saiu da seleção. Volte à página anterior.':'Nenhum pedido nesta seleção.'),
        ...((pages>1||r.page>pages)?[between(h('small',{role:'status'},'Página '+fmt(r.page)+' de '+fmt(pages)+' • '+fmt(r.total_groups)+' grupos'),row(before,next))]:[]))
    }catch(e){
      if(ticket!==sequence)return
      output.replaceChildren(h('p',{role:'alert'},'Relatório indisponível. '+e.message),btn('Consultar novamente',()=>show(page)))
    }
  }
  env.onchange=state.onchange=draw
  return {draw,node:panel(between(title('Pedidos por empresa'),link('Ver pedidos individuais','pedidos')),
    full?note('Histórico completo de pedidos registrados no portal. O servidor aplica os filtros antes de paginar.'+(data.order_list?' Consulte a confirmação em Pedidos.':' A lista de pedidos individuais continua limitada aos 200 mais recentes.')):
      note('Esta central fornece uma amostra de até 200 pedidos recentes de todas as empresas, antes dos filtros. Períodos e empresas podem ter registros mais antigos fora da amostra.'),
    !full&&source.length>0&&small('A amostra vai de '+date(source.at(-1).created_at)+' a '+date(source[0].created_at)+' pela criação.'),
    small('O filtro de datas considera a criação do pedido. A soma inclui os pedidos atualmente pagos. A data de recebimento não está disponível aqui. Homologação e ambientes não identificados ficam separados da produção.'),
    box('filters',env,state,period.start,period.end),period.shortcuts,period.hint,output)}
}

const orderEnvironment={live:'Produção',sandbox:'Homologação',unknown:'Não identificado'}
let orderView=null
function orderSummary(r,focus){
  if(!r.groups.length)return null
  const save=btn('Exportar totais CSV',()=>{
    const rows=[['Ambiente','Situação','Pedidos','Valor nominal em centavos'],
      ...r.groups.map(g=>[orderEnvironment[g.mode],statusLabel[g.status],g.count,g.cents])]
    const csv='\uFEFF'+rows.map(a=>a.join(';')).join('\r\n')+'\r\n'
    const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}))
    const a=h('a',{href:url,download:'totais-pedidos.csv'})
    document.body.append(a);a.click();a.remove()
    setTimeout(()=>URL.revokeObjectURL(url),30000)
  })
  const groups=Object.entries(orderEnvironment).flatMap(([mode,name])=>{
    const lines=r.groups.filter(g=>g.mode===mode)
    if(!lines.length)return []
    return [tight(strong(name),row(...lines.map(g=>btn(statusLabel[g.status]+' · '+fmt(g.count)+' · '+money(g.cents),()=>focus(mode,g.status)))))]
  })
  return stack(between(title('Totais da seleção'),save),
    small(fmt(r.companies)+(r.companies===1?' empresa':' empresas')+' em todas as páginas. Os valores são os preços registrados nos pedidos. Somente a linha Pago em produção entra na receita.'),
    small('Selecione um total para filtrar por ambiente e situação. O CSV reúne os totais em centavos, sem identificar clientes.'),
    ...groups)
}
function orders(){
  function reconcile(o){
    if(o.status==='review')return 'Revisão manual necessária'
    if(!owner() || !['pending','uncertain','creating','paid'].includes(o.status))return '—'
    if(!['live','sandbox'].includes(o.mode))return 'Verifique o ambiente do pedido'
    const paid=o.status==='paid'
    const effect=paid?'A consulta pode identificar divergências posteriores e encaminhar o pedido para revisão.':
      'A confirmação do pagamento pode renovar a licença.'
    return btn(paid?'Rever pagamento':'Conciliar',()=>confirmAction('Consultar pagamento',
      'Consultar o provedor para o pedido '+o.id+' de '+company(o.company_id)+' ('+money(o.amount_cents)+', '+orderEnvironment[o.mode]+')? '+effect+' A consulta não cria outra cobrança.',
      'payment.reconcile',{order_id:o.id},'Consulta processada.'))
  }
  if(data.order_list){
    const queue=data.order_queue===true,revision=rev
    const remembered=orderView?.queue===queue?orderView:null
    const output=stack()
    const query=input('lookup','Pedido ou plano','',{maxlength:160,placeholder:'Parte do identificador ou plano'})
    const tenant=select('order_company','Empresa',[['','Todas'],...companiesOptions(false).slice(1)],'')
    const state=select('order_status','Situação atual',[['','Todas'],...(queue?[['outstanding','Todas as pendências']]:[]),...['creating','uncertain','pending','paid','review'].map(k=>[k,statusLabel[k]??k])],'')
    const env=select('order_mode','Ambiente',[['','Todos'],...Object.entries(orderEnvironment)],'')
    const by=select('order_date','Filtrar e ordenar por',[['created_at','Criação'],['paid_at','Confirmação registrada']],'created_at')
    const direction=select('order_direction','Ordem',[['desc','Mais recentes primeiro'],['asc','Mais antigos primeiro']],'desc')
    const period=dateWindow('order','Data',-1,draw)
    const fields={search:query,company_id:tenant,mode:env,status:state,date_field:by,start:period.start,end:period.end,...(queue?{direction}:{})}
    if(remembered){
      for(const [name,field] of Object.entries(fields))control(field).value=remembered.filters[name]
    }
    let sequence=0,timer
    function draw(){show(1)}
    function focus(mode,status){
      control(env).value=mode
      control(state).value=status
      draw()
    }
    async function show(page){
      clearTimeout(timer)
      if(revision!==rev)return
      const ticket=++sequence
      if(!period.valid(output))return
      const filters=Object.fromEntries(Object.entries(fields).map(([key,f])=>[key,valueOfField(f).trim()]))
      orderView={queue,filters,page}
      output.replaceChildren(h('p',{role:'status'},'Consultando pedidos…'))
      try{
        const r=await api('saas.read',{report:queue?'order_queue':'order_list',...filters,page,limit:20})
        if(ticket!==sequence||revision!==rev)return
        if(!r.available){output.replaceChildren(empty('A fonte de pedidos ainda não está disponível.'));return}
        const pages=Math.max(1,Math.ceil(r.count/r.limit))
        if(page>pages)return show(pages)
        const prev=btn('Página anterior',()=>show(page-1))
        const next=btn('Próxima página',()=>show(page+1))
        prev.disabled=page<=1;next.disabled=page>=pages
        const summary=queue?orderSummary(r,focus):null
        output.replaceChildren(...(summary?[summary]:[]),between(h('small',{role:'status'},fmt(r.count)+(r.count===1?' pedido':' pedidos')+' · Página '+fmt(page)+' de '+fmt(pages)),row(prev,next)),
          table(['Pedido','Ambiente','Empresa','Plano','Valor','Situação','Criação','Confirmação','Conciliação'],r.rows.map(o=>[
            o.id,o.mode==='live'?badge('Produção','good'):o.mode==='sandbox'?badge('Homologação','warn'):badge('Não identificado','warn'),
            company(o.company_id),tight(strong(o.plan_name),small(fmt(o.days)+' dias')),money(o.amount_cents),status(o.status),
            date(o.created_at),o.paid_at?date(o.paid_at):'Sem registro',reconcile(o)
          ]),'Nenhum pedido nesta seleção.'))
      }catch(e){
        if(ticket===sequence&&revision===rev)output.replaceChildren(h('p',{role:'alert'},'Consulta indisponível. '+e.message),btn('Consultar novamente',()=>show(page)))
      }
    }
    for(const field of [tenant,state,env,by,direction])field.onchange=draw
    control(query).oninput=()=>{sequence++;clearTimeout(timer);output.replaceChildren(small('Consultando pedidos…'));timer=setTimeout(draw,250)}
    const reset=btn('Limpar filtros',()=>{
      for(const f of [query,tenant,state,env,period.start,period.end])control(f).value=''
      control(by).value='created_at';control(direction).value='desc';draw()
    })
    const queueButton=queue&&btn('Ver pendências',()=>{
      control(state).value='outstanding';control(by).value='created_at';control(direction).value='asc';draw()
    },'primary')
    show(remembered?.page??1)
    return [head('Pedidos','Histórico completo das assinaturas registradas no portal.',link('Ver relatórios','relatorios')),
      panel(queue&&between(small('Ver pendências reúne criação, resultado incerto, espera de pagamento e revisão, pela criação mais antiga. Mantém empresa, ambiente, busca e período.'),queueButton),
        box('filters',query,tenant,state,env),box('filters',by,period.start,period.end,queue&&direction),between(period.shortcuts,reset),period.hint,
        small('A confirmação corresponde ao registro local do pagamento. Esse filtro inclui somente pedidos com data de confirmação, inclusive os enviados depois para revisão.'),output)]
  }
  return [head('Pedidos','Até 200 solicitações recentes de assinatura registradas pelo portal.',link('Ver relatórios','relatorios')),
    panel(data.orders==null?empty('A fonte de pedidos ainda não está disponível.'):searchable(['Pedido','Ambiente','Empresa','Plano','Valor','Situação','Criação','Conciliação'],data.orders.map(o=>[o.id,o.mode==='live'?badge('Produção','good'):o.mode==='sandbox'?badge('Homologação','warn'):'Indisponível',company(o.company_id),o.plan_name,money(o.amount_cents),status(o.status),date(o.created_at),reconcile(o)]),'Nenhum pedido registrado.'))]
}
function loginSecurity(){
  const required=data.settings.admin_login_totp!==false
  const verb=required?'Desativar':'Ativar'
  const open=()=>modal(verb+' autenticador no login',[
    p(required?'As contas administrativas poderão entrar só com usuário e senha.':'As contas administrativas passarão a usar o autenticador a cada login.'),
    small('Todas as sessões do Superadmin serão encerradas. Confirme com sua senha e um código ainda não usado. Se acabou de entrar, aguarde o próximo código.'),
    password(),otp()
  ],'Confirmar alteração',async v=>{
    const result=await api('auth.setLoginPolicy',{required:!required,...v},crypto.randomUUID())
    if(result.required!==!required)throw new Error('Atualize a página para conferir o estado da configuração.')
    return ()=>login('Configuração salva. Entre novamente.')
  },undefined,required)
  return panel(title('Segurança do Superadmin'),between(tight(strong('Autenticador no login'),small('Aplica-se a todas as contas administrativas. As operações críticas continuam exigindo verificação adicional.')),
    badge(required?'Ativado':'Desativado',required?'good':'warn')),row(btn(verb+' no login',open,required?'':'primary','shield')))
}
function settings(){
  const a=data.settings,message=feedback()
  const duration=number('trial_hours','Duração do teste',a.trial_hours,1,720)
  const unit=select('unit','Unidade',[['hours','Horas'],['days','Dias']],'hours')
  unit.onchange=()=>{const days=unit.querySelector('select').value==='days',el=duration.querySelector('input')
    el.value=days?(Number(el.value)%24===0?Number(el.value)/24:''):el.value?Number(el.value)*24:'';el.max=days?30:720}
  const form=h('form',{class:'form'},box('fields',duration,unit,input('base_domain','Domínio base',a.base_domain,{},mounted?'Use '+location.hostname+' sem protocolo, porta ou caminho.':''),select('verification_channel','Canal de verificação',[['smtp','E-mail (SMTP)'],['whatsapp','WhatsApp'],['telegram','Telegram']],a.verification_channel||'smtp')),
    small('O prazo vale para novos testes. Informe de 1 a 720 horas ou de 1 a 30 dias inteiros. A entrega do código depende do serviço configurado.'),
    text('reserved_subdomains','Identificadores reservados para outros serviços',a.reserved_subdomains||''),
    small('Separe os nomes por vírgula ou linha. Use de 3 a 30 caracteres, sem incluir o domínio base. A reserva impede novas atribuições.'),
    mounted&&toggle('prefer_subdomains','Ativar subdomínios nos endereços das empresas',a.prefer_subdomains),
    mounted&&small('Ative somente após validar DNS wildcard, HTTPS e o encaminhamento autorizado para o portal. A opção libera os subdomínios cadastrados e muda os novos links de acesso. Os caminhos /gestor-saas/empresa/ continuam disponíveis. Desative para voltar a usar somente os caminhos.'),
    toggle('maintenance','Modo de manutenção',a.maintenance),text('message','Mensagem de manutenção',a.message),message,owner()&&row(h('button',{type:'submit',class:'primary'},'Salvar configurações')))
  if(!owner())Array.from(form.elements).forEach(el=>el.disabled=true)
  formRun(form,message,async v=>{
    const {unit,...body}=v
    const done=await change('saas.settings',{...body,trial_hours:Number(v.trial_hours)*(unit==='days'?24:1),maintenance:!!v.maintenance,...(mounted?{prefer_subdomains:!!v.prefer_subdomains}:{})},'Configurações salvas.')
    await done()
  })
  return [head('Configurações','Parâmetros globais do cadastro SaaS e dos serviços conectados.'),!owner()&&note('Somente proprietários podem alterar estas configurações.'),panel(title('Cadastro e manutenção'),form),owner()&&loginSecurity()]
}
const providers={
 evolution:['Evolution API','url','instance'],api_football:['API-Football','url','season','leagues','times','timezone','limit'],
 telegram:['Telegram','url'],gemini:['Gemini','url','model','limit'],deepseek:['DeepSeek','url','model','limit'],openai:['OpenAI','url','model','limit'],
 elevenlabs:['ElevenLabs','url','model','voice'],mercado_pago:['Mercado Pago','merchant'],mercado_pago_webhook:['Webhook do Mercado Pago'],
 infinity_pay:['Infinity Pay','merchant'],xui:['XUI.one','url','version'],smtp:['E-mail (SMTP)','host','port','user','sender']
}
const configLabels={url:'Endereço HTTPS',instance:'Instância',model:'Modelo',limit:'Limite',version:'Versão',timezone:'Fuso horário',season:'Temporada',leagues:'Ligas',times:'Horários',voice:'Voz',merchant:'Recebedor',host:'Servidor SMTP',port:'Porta',user:'Usuário SMTP',sender:'E-mail remetente'}
const providerName=k=>providers[k]?.[0]??k
function serviceSummary(s){
  const flag=(ok,on,off)=>badge(ok?on:off,ok?'good':'')
  const mode=({sandbox:'Homologação',live:'Produção'})[s.checkout]||'Desligado'
  return panel(title('Disponibilidade local'),small('A leitura usa as permissões deste serviço e a configuração salva. Nenhuma mensagem, cobrança ou consulta externa é enviada.'),
    table(['Recurso','Condição local','Escopo'],[
      ['Chat de texto',flag(s.chat,'Autorizado','Desligado'),'Depende de licença, cota e provedor por empresa'],
      ['Checkout · '+mode,flag(s.payment_configured,'Configuração disponível','Indisponível'),'Recebedor e webhook globais'],
      ...[['smtp','E-mail'],['whatsapp','WhatsApp via Evolution'],['telegram','Telegram']].map(([key,label])=>[label,flag(s.notifications[key],'Configuração disponível','Indisponível'),'Verificação de cadastro'])
    ]))
}
function serviceReport(){
  const target=stack()
  async function read(){
    target.replaceChildren(small('Conferindo configuração local…'))
    try{
      const result=await api('saas.read',{report:'services'})
      target.replaceChildren(serviceSummary(result))
    }catch(e){
      target.replaceChildren(h('p',{role:'alert'},e.message),btn('Consultar novamente',read))
    }
  }
  read()
  return target
}
function integrations(){
  return [head('Integrações',owner()?'Gerencie credenciais por empresa ou no escopo global.':'Consulte configurações por empresa ou no escopo global. Somente proprietários podem alterá-las.',owner()&&btn('Configurar integração',()=>integrationForm(),'primary','plus')),
    ...(data.service_report?[serviceReport()]:[]),
    note('A configuração salva não comprova conexão. O token do Mercado Pago e o segredo do webhook têm cadastros separados.'),
    panel(searchable(['Serviço','Escopo','Credencial','Uso habilitado','Configuração'],data.integrations.map(a=>[
      providerName(a.provider),company(a.company_id),a.configured?'Armazenada':'Ausente',badge(a.enabled?'Sim':'Não',a.enabled?'good':''),
      btn(owner()?'Editar':'Consultar',()=>integrationForm(a))]),'Nenhuma integração configurada.'))]
}
function integrationForm(a){
  const scope=select('company_id','Escopo',companiesOptions(),a?.company_id??'')
  const service=select('provider','Serviço',Object.keys(providers).map(k=>[k,providerName(k)]),a?.provider??'evolution')
  if(a){scope.lastChild.disabled=true;service.lastChild.disabled=true}
  const detail=stack()
  function rebuild(){
    const provider=service.lastChild.value,company_id=scope.lastChild.value
    const existing=data.integrations.find(i=>i.provider===provider&&i.company_id===company_id)
    detail.replaceChildren(box('fields',(providers[provider]||[]).slice(1).map(k=>
      input(k,configLabels[k],existing?.config?.[k],{type:({url:'url',sender:'email',port:'number'})[k]||'text',required:provider==='smtp',autocomplete:'off'}))),
      note('Use os campos acima apenas para parâmetros públicos. Não inclua credenciais na URL.'))
    if(['gemini','deepseek','openai'].includes(provider))detail.append(note('Para o assistente do portal, selecione a empresa, informe o modelo e a credencial e habilite o uso. Deixe o endereço vazio ou informe a origem HTTPS oficial. O limite mensal de solicitações é definido no plano da empresa.'))
    if(provider==='api_football')detail.append(note('Para consultar jogos, selecione uma empresa, informe o ano da temporada, IDs de ligas separados por vírgulas e um fuso como America/Sao_Paulo. O limite opcional é de 1 a 40 itens. Deixe o endereço vazio ou use https://v3.football.api-sports.io.'))
    if(owner())detail.append(input('secret',provider==='mercado_pago_webhook'?'Segredo do webhook':'Credencial protegida','',{type:'password',autocomplete:'new-password',required:!existing},
      existing?'Já existe uma credencial. Deixe em branco para mantê-la.':'Informe a credencial. Ela não será exibida após a gravação.'))
    detail.append(toggle('enabled','Habilitar uso pelos serviços conectados',existing?.enabled??false))
  }
  scope.onchange=rebuild;service.onchange=rebuild;rebuild()
  const d=modal(owner()?'Configurar integração':'Consultar integração',[box('fields',scope,service),detail],owner()?'Salvar integração':null,v=>{
    const {enabled,secret,company_id,provider,...config}=v
    return change('saas.integration',{company_id:a?.company_id??company_id,provider:a?.provider??provider,config,secret,enabled:!!enabled},'Configuração salva. Conexão externa não verificada.')
  })
  if(!owner())d.querySelectorAll('input,select').forEach(el=>el.disabled=true)
}
function posts(){
  return [head('Avisos e novidades','Comunicados em texto para o portal. O escopo global inclui todas as empresas.',edit()&&btn('Novo comunicado',()=>postForm(),'primary','plus')),
    panel(searchable(['Título','Tipo','Público','Exibição','Alterado em','Ação'],data.posts.map(a=>[
      a.title,a.kind==='news'?'Novidade':'Aviso',company(a.company_id),badge(a.active?'Visível':'Oculto',a.active?'good':''),date(a.at),
      btn(edit()?'Editar':'Ler',()=>edit()?postForm(a):modal(a.title,box('pre',a.body)))]),'Nenhum comunicado.'))]
}
function postForm(a={}){
  modal(a.id?'Editar comunicado':'Novo comunicado',[
    a.id?note('Público • '+company(a.company_id)):select('company_id','Público',companiesOptions(),''),
    select('kind','Tipo',[['notice','Aviso'],['news','Novidade']],a.kind),input('title','Título',a.title,{required:true}),
    text('body','Mensagem',a.body,true),toggle('active','Exibir no portal',a.active??false)
  ],'Salvar comunicado',v=>change('saas.post',{...v,active:!!v.active,...(a.id?{id:a.id,company_id:a.company_id}:{})},'Comunicado salvo.'))
}
function tickets(){
  const add=()=>modal('Novo ticket',[select('company_id','Empresa',companiesOptions(false),'',true),input('title','Assunto','',{required:true}),text('body','Mensagem','',true)],'Abrir ticket',v=>change('saas.ticket',v,'Ticket registrado.'))
  return [head('Suporte','Conversas vinculadas à empresa. Nenhuma mensagem externa é enviada por esta tela.',edit()&&data.companies.length>0&&btn('Novo ticket',add,'primary','plus')),
    panel(searchable(['Assunto','Empresa','Situação','Última alteração','Conversa'],data.tickets.map(a=>[
      a.title,company(a.company_id),status(a.status),date(a.at),btn('Abrir',()=>ticketForm(a))]),'Nenhum ticket.'))]
}
function ticketForm(a){
  modal(a.title,[p(company(a.company_id)),a.messages.map(m=>panel(small((m.author||'Mensagem')+' · '+date(m.at)),box('pre',m.body))),
    edit()&&text('body','Resposta'),edit()&&select('status','Situação',[['open','Aberto'],['closed','Fechado']],a.status)],
    edit()?'Salvar ticket':null,v=>change('saas.ticket',{id:a.id,...v},'Ticket atualizado.'))
}
function audits(events){
  const admin=table(['Data','Usuário','Operação','Resultado'],events.map(e=>[date(e.at),e.username,e.action,e.result]))
  const saas=table(['Data','Responsável','Operação','Registro','Motivo'],data.events.map(e=>[date(e.at),e.actor,e.action,e.id,e.reason]))
  admin.enableFilter?.('Filtrar ações administrativas');saas.enableFilter?.('Filtrar alterações comerciais') /* v0.1.1 */
  return [head('Auditoria','Registros recentes, em horário de Brasília.'),panel(title('Administração e acesso'),admin),panel(title('Alterações comerciais'),saas)]
}
function access(a){
  currentSession=a.sessions.find(s=>s.current)?.id
  return [head('Usuários e sessões',owner()?'Contas globais do Superadmin. Os perfis são independentes dos papéis de empresa.':'Consulte e encerre suas sessões administrativas.',owner()&&btn('Novo usuário',addAdmin,'primary','plus')),
    owner()&&panel(title('Administradores'),searchable(['Usuário','Perfil','Situação','Acesso'],a.users.map(u=>[
      u.username,role[u.role],badge(u.active?'Ativo':'Desativado',u.active?'good':''),
      u.username===me.username?'Sua conta':btn(u.active?'Desativar':'Ativar',()=>confirmAction('Alterar acesso de '+u.username,'As sessões dessa conta serão encerradas.','auth.toggle',{username:u.username,active:!u.active},'Acesso atualizado.'))]))),
    panel(title('Sessões ativas'),small('O vencimento considera o limite de inatividade no momento da consulta.'),table(['Usuário','Entrada','Vencimento','Ação'],a.sessions.map(s=>[
      row(s.username,s.current&&badge('Atual','warn')),date(s.created),date(s.expires),
      btn('Encerrar',()=>confirmAction('Encerrar sessão','Encerrar esta sessão de '+s.username+'?','auth.revoke',{id:s.id},'Sessão encerrada.','','danger'),'danger')])))]
}
function addAdmin(){
  const alphabet='ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'
  const seed=Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>alphabet[b&31]).join('')
  const reveal=h('input',{type:'password',readonly:true,value:seed,autocomplete:'off',spellcheck:'false'})
  const show=btn('Mostrar chave',()=>{reveal.type=reveal.type==='password'?'text':'password';show.textContent=reveal.type==='password'?'Mostrar chave':'Ocultar chave'})
  modal('Novo usuário administrativo',[
    input('username','Usuário','',{required:true,autocomplete:'off',minlength:3,maxlength:64}),
    select('role','Perfil',Object.entries(role),'viewer'),small('Leitura permite consulta. Operadores também gerenciam empresas, licenças, planos, avisos e suporte. Proprietários podem alterar configurações globais e integrações, administrar acessos e instalar upgrades.'),
    password(true),small('Use de 12 a 256 caracteres.'),note('Faça a inscrição com o titular presente. No aplicativo autenticador, adicione uma chave manual TOTP, SHA-1, seis dígitos, período de 30 segundos. A chave só aparece nesta inscrição.'),
    field('Chave de inscrição',reveal),row(show),otp()
  ],'Criar usuário',v=>change('auth.add',{...v,seed},'Conta administrativa criada. Aguarde o próximo código para entrar.'))
}
const validDigest=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value)
const digestLine=(label,value)=>tight(small(label),validDigest(value)?h('code',{},value):small('Indisponível nesta central.'))
function backupScope(s){
  return 'A cópia inclui o catálogo e os pacotes disponíveis da versão ativa e da anterior. '+
    (s.control_backup?'O banco administrativo também é copiado.':'O banco administrativo fica fora da cópia.')+
    ' Mantenha cópias separadas das chaves, do PocketBase, do site publicado e dos demais serviços da VPS.'
}
async function unchangedRelease(previous){
  const latest=await api('upgrade.status')
  if(latest.pending||['version','previous','sha256','backend_enabled','backend_active','key_sha256','control_backup'].some(k=>latest[k]!==previous[k])){
    throw new Error('O estado da central mudou. Cancele, atualize os dados e confira a versão antes de continuar.')
  }
}
function rollbackDialog(s){
  modal('Voltar à versão '+s.previous,[
    strong('Versão '+s.version+' → '+s.previous),
    note('O serviço faz uma cópia antes do retorno. A troca reativa o pacote anterior. Os registros comerciais permanecem no estado atual.'),
    s.backend_active===true&&p('O retorno troca o código Python gerenciado. Ao retornar a um pacote de interfaces, os serviços usam os módulos de base definidos pelo instalador para essa versão. O índice adicionado ao banco pode permanecer. Confira a compatibilidade e reserve uma janela de manutenção.'),
    p('A publicação do Gestor React no domínio é independente. Confira a versão, o histórico e os serviços vinculados após o retorno.'),
    small(backupScope(s))
  ],'Confirmar',async()=>{
    await unchangedRelease(s)
    return change('upgrade.rollback',{},'Versão alterada. Confira o histórico e reabra a versão ativa.','',s.previous)
  },undefined,true)
}
function upgrades(s){
  const actions=[]
  if(owner()){
    if(s.pending)actions.push(btn('Recuperar operação',()=>confirmAction('Recuperação controlada','Verificar a troca interrompida e reconciliar a versão ativa? Confira o histórico após a recuperação.','upgrade.recover',{},'Recuperação processada. Confira o histórico.')))
    else{
      actions.push(btn('Criar backup',()=>confirmAction('Criar backup','Salvar uma cópia da versão '+s.version+'? '+backupScope(s),'upgrade.backup',{},'Backup registrado. Confira a cópia em Backups.')))
      if(s.previous)actions.push(btn('Voltar à versão '+s.previous,()=>rollbackDialog(s)))
    }
  }
  const history=table(['Quando','Ação','Versão','Resultado','Detalhe'],s.history.map(e=>[date(e.at),e.action,e.version,e.result,e.detail]),'Sem operações registradas.')
  history.enableFilter?.('Filtrar histórico de versões') /* v0.1.1 */
  const reload=btn('Reabrir versão ativa',()=>location.reload(),'','refresh')
  const hasBackend=typeof s.backend_enabled==='boolean'
  const loaded=new URL(document.baseURI).pathname.split('/').at(-2)
  const stale=validDigest(s.sha256)&&validDigest(loaded)&&loaded!==s.sha256
  const last=s.history[0]
  return [head('Central de upgrades','Consulte a versão ativa e confira o alcance de cada troca. A publicação do Gestor React no domínio e a administração do PocketBase são operações separadas.',reload),
    panel(between(tight(small('Versão ativa no servidor'),box('value',s.version||'Indisponível')),badge(s.pending?'Recuperação pendente':'Sem operação pendente',s.pending?'warn':'good')),
      row(badge('Versão anterior • '+(s.previous||'Indisponível')),
        validDigest(s.sha256)&&badge(s.backend_active===true?'Pacote ativo com Python':'Pacote ativo de interface'),
        badge(s.backend_enabled===true?'Atualização de Python habilitada':hasBackend?'Atualização de Python desabilitada':'Central de interfaces')),
      stale&&note('Esta aba ainda usa os arquivos da versão anterior. Selecione Reabrir versão ativa para carregar a interface instalada.'),
      s.backend_active===true&&small('Para manter os módulos Python gerenciados, use outro pacote completo na próxima atualização.'),
      s.backend_enabled===false&&small('Para pacotes de formato 3, o operador precisa preparar a central e os dois serviços de API com Python 3.12.'),
      validDigest(s.sha256)&&digestLine('SHA-256 do pacote ativo',s.sha256),
      last&&small('Último registro • '+date(last.at)+' • '+last.action+' • '+last.result+' • '+last.detail),
      s.pending&&note('A central registrou uma troca interrompida. Confira o histórico e solicite a recuperação antes de outra instalação.'),
      !owner()&&small('Consulta de versões, backups e histórico. A operação da central exige o perfil de proprietário.'),
      row(...actions)),
    panel(title('Origem dos pacotes'),
      digestLine('SHA-256 do arquivo PEM da chave pública de atualização configurada no serviço',s.key_sha256),
      !validDigest(s.key_sha256)&&small('Solicite ao operador que confira a chave configurada no serviço antes de instalar.'),
      small('Compare essa impressão com a referência do responsável pela instalação, obtida por um canal independente. Compare o ZIP com o resumo divulgado para a versão. São dois valores diferentes.'),
      small('Se houver divergência ou se a chave precisar mudar, interrompa a instalação e procure o operador do servidor. A confiança é configurada fora do painel. Nunca envie uma chave privada.')),
    owner()&&!s.pending&&upload(s),
    panel(title('Backups'),note(backupScope(s)),
      small('O ensaio confere a cópia em uma pasta isolada e preserva o ambiente ativo. Restaurar dados em produção exige reconciliação fora do painel.'),
      table(['Cópia registrada','Restauração'],s.backups.map(b=>[h('code',{},b),
        owner()&&!s.pending?btn('Ensaiar restauração',()=>confirmAction('Ensaiar restauração','Verificar o backup '+b+' em uma cópia separada, sem substituir os arquivos ou dados ativos?','upgrade.restore',{name:b},'Ensaio processado.')):'—']),'Nenhum backup registrado.')),
    panel(title('Histórico de versões'),history),
    /* BEGIN v0.2.1 */
    owner()&&publicationPanel(s.pending)
    /* END v0.2.1 */
  ]
}
/* BEGIN v0.2.1 */
function publicationPanel(upgradePending){
  const message=feedback(),body=stack()
  const section=panel(title('Publicação do Gestor React'),
    small('A instalação do pacote e a publicação na pasta pública são operações separadas. O destino é definido no serviço. O painel não aceita caminhos ou comandos.'),
    message,body)
  const valid=hash=>typeof hash==='string'&&/^[a-f0-9]{64}$/.test(hash)
  const hashRow=(label,hash)=>valid(hash)&&tight(small(label),h('code',{},hash))
  let importing=false
  function approvalForm(s){
    const request=s.approval_request
    const fields=['format','product','installation','target_sha256','package','previous_index','approval_id','version']
    const exact=(obj,keys)=>obj!==null&&typeof obj==='object'&&!Array.isArray(obj)&&
      Object.keys(obj).length===keys.length&&keys.every(k=>Object.hasOwn(obj,k))
    if(!exact(request,fields)||request.format!==1||typeof request.product!=='string'||
       request.version!==s.version||request.package!==s.sha256||request.previous_index!==(s.rollback_sha256||s.public_sha256)||
       ![request.installation,request.target_sha256,request.package,request.previous_index,request.approval_id].every(valid)){
      return note('O pedido de autorização está incompleto ou diverge da prévia. Confira novamente antes de assinar.')
    }
    const download=btn('Baixar pedido de autorização',()=>{
      const file=new Blob([JSON.stringify(request,null,2)+'\n'],{type:'application/json'})
      const url=URL.createObjectURL(file)
      const a=h('a',{href:url,download:'solicitacao.json'})
      document.body.append(a);a.click();a.remove()
      setTimeout(()=>URL.revokeObjectURL(url),30000)
    })
    const file=input('approval','Autorização assinada','',{type:'file',accept:'.json,application/json',required:true},
      'Selecione apenas o JSON assinado de até 8 KiB. A chave privada fica na estação do operador.')
    const response=feedback()
    const form=h('form',{class:'form'},file,response,
      row(h('button',{type:'submit',class:'primary'},icon('upload'),'Importar autorização')))
    file.onchange=()=>tell(response,'')
    formRun(form,response,async v=>{
      const f=v.approval
      if(!f.size||f.size>8192)throw new Error('Selecione um JSON assinado de até 8 KiB.')
      let signed
      try{signed=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(await f.arrayBuffer()))}
      catch{throw new Error('O arquivo deve ser um JSON assinado em UTF-8.')}
      if(!exact(signed,['request','signature'])||typeof signed.signature!=='string'||
         !/^[A-Za-z0-9+/]{86}==$/.test(signed.signature))throw new Error('Formato de autorização inválido. Selecione a resposta assinada do operador.')
      if(!exact(signed.request,fields)||fields.some(k=>signed.request[k]!==request[k])){
        throw new Error('A autorização não corresponde a este pedido. Confira novamente o pacote e o destino.')
      }
      if(importing||!form.isConnected)throw new Error('Confira a prévia atual antes de importar.')
      importing=true
      try{
        await write('upgrade.public_approve',signed)
      }finally{importing=false}
      const current=await read(true)
      if(current?.approved&&current.sha256===request.package){
        tell(message,'Autorização confirmada. A alteração da página ainda exige uma confirmação separada.','success')
      }else if(current){
        tell(message,'A nova consulta não confirmou a aprovação deste pacote. Confira o estado antes de prosseguir.')
      }
    })
    return panel(title('Autorização do operador'),
      p('Baixe o pedido e confira a instalação, o destino, o pacote e a página anterior com as referências aprovadas. Depois de verificar a compatibilidade, assine o pedido na estação do operador e importe a resposta.'),
      hashRow('Instalação',request.installation),hashRow('Destino autorizado',request.target_sha256),
      hashRow('Página anterior vinculada ao pedido',request.previous_index),hashRow('Identificador do pedido',request.approval_id),row(download),form)
  }
  function confirm(s,back){
    const digest=back?s.rollback_sha256:s.sha256
    if(!valid(digest))return
    const heading=back?'Reverter publicação do Gestor':'Publicar Gestor React'
    modal(heading,[
      note(back?'A página inicial anterior voltará a atender os acessos no destino autorizado. O banco permanece inalterado.':'A página inicial do Gestor no destino autorizado passará a usar os arquivos desta versão. A mudança afeta os usuários do destino. O banco permanece inalterado.'),
      hashRow(back?'SHA-256 da página a restaurar':'SHA-256 do pacote aprovado',digest),
      hashRow('SHA-256 da página pública na consulta',s.public_sha256)
    ],back?'Confirmar reversão':'Confirmar publicação',
      ()=>change(back?'upgrade.public_rollback':'upgrade.public_publish',{sha256:digest},'',digest),
      undefined,true)
  }
  async function read(preview){
    if(importing)return
    body.replaceChildren()
    tell(message,preview?'Conferindo a publicação…':'Consultando destino…','progress')
    try{
      const s=preview?await write('upgrade.public_preview',{}):await api('upgrade.public_status')
      if(s.enabled!==true){
        tell(message,s.message||'Destino de publicação indisponível. A configuração inicial é externa ao painel.','progress')
        body.append(btn('Consultar destino',()=>read(false)))
        return
      }
      tell(message,'')
      body.append(between(strong('Versão do pacote · '+(s.version||'Indisponível')),
          badge(s.approved?'Compatibilidade aprovada':'Sem aprovação de compatibilidade',s.approved?'good':'warn')),
        p(s.message||'Confira o destino antes de publicar.'))
      if(s.pending)body.append(note('A publicação anterior exige conferência. Verifique o estado do destino e o histórico.'))
      if(upgradePending){body.append(note('Resolva primeiro a operação pendente na central de upgrades.'));return}
      if(preview){
        body.append(small('Arquivos • '+fmt(s.files)+' · Novos • '+fmt(s.new_files)+' · Tamanho em bytes • '+fmt(s.size)))
        for(const item of [hashRow('Pacote instalado',s.sha256),hashRow('Página pública atual',s.public_sha256),hashRow('Página para reversão',s.rollback_sha256)])if(item)body.append(item)
        if(s.backup)body.append(tight(small('Referência de backup'),h('code',{},s.backup)))
        if(s.approval_request)body.append(approvalForm(s))
      }
      const actions=row(btn(preview?'Conferir novamente':'Conferir publicação',()=>read(true)))
      if(preview&&!s.pending&&s.approved&&s.can_publish&&valid(s.sha256))actions.append(btn('Publicar Gestor React',()=>confirm(s,false),'primary','upload'))
      if(preview&&s.can_rollback&&valid(s.rollback_sha256))actions.append(btn('Reverter publicação',()=>confirm(s,true),'danger'))
      body.append(actions)
      return s
    }catch(e){
      tell(message,'Publicação indisponível. '+e.message)
      body.append(btn('Consultar destino',()=>read(false)))
    }
  }
  read(false)
  return section
}
/* END v0.2.1 */

function packageScope(r){
  if(r.product==='gestor-full-suite-v3')return 'Interfaces e backend Python'
  return r.files.some(f=>f.includes('/'))?'Interfaces do Superadmin, portal e Gestor':'Interface do Superadmin'
}
function upload(s){
  const file=input('package','Pacote assinado','',{type:'file',accept:'.zip,application/zip',required:true},'ZIP de até 32 MiB. A validação não instala a versão.')
  const expected=input('expected_sha256','SHA-256 esperado do ZIP (opcional)','',{autocomplete:'off',spellcheck:'false',autocapitalize:'none',maxlength:96},
    'Cole os 64 caracteres publicados para esta versão. Se preenchido, o navegador confere o valor antes de enviar o arquivo.')
  const preview=stack(),message=feedback()
  const form=h('form',{class:'form'},file,expected,row(h('button',{type:'submit',class:'primary'},icon('upload'),'Validar pacote')),message,preview)
  file.onchange=expected.oninput=()=>{preview.replaceChildren();tell(message,'')}
  formRun(form,message,async v=>{
    preview.replaceChildren()
    const archive=v.package,reference=v.expected_sha256.trim().toLowerCase()
    if(!archive.size||archive.size>32*1024*1024)throw new Error('Escolha um pacote não vazio de até 32 MiB.')
    if(reference&&!validDigest(reference))throw new Error('O SHA-256 esperado deve conter exatamente 64 caracteres hexadecimais.')
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await archive.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('')
    if(reference&&hash!==reference)throw new Error('O SHA-256 do ZIP diverge da referência. O arquivo não foi enviado. Confira a origem antes de prosseguir.')
    const r=await write('upgrade.preview',archive)
    if(hash!==r.sha256)throw new Error('O resumo do arquivo não corresponde à prévia. Selecione o pacote novamente.')
    const full=r.product==='gestor-full-suite-v3'
    if(!Array.isArray(r.files)||!Array.isArray(r.migrations)||!r.version||
      (full&&(!Number.isInteger(r.backend_files)||r.backend_files<1||!Array.isArray(r.backend_migrations)))){
      throw new Error('Prévia incompleta. Confira a compatibilidade da central com o pacote.')
    }
    const details=(name,list)=>h('details',{},h('summary',{},name+' ('+list.length+')'),list.length?h('ul',{},list.map(v=>h('li',{},h('code',{},v)))):p('Nenhum item.'))
    const swap='Versão '+s.version+' → '+r.version
    const scope=packageScope(r)
    const trust=reference?'O navegador confirmou a referência do ZIP informada.':'Nenhuma referência externa foi informada. Compare o SHA-256 do ZIP com a referência da versão.'
    const impact=full?'Esta versão inclui código Python que será executado pelo serviço gerenciado. Revise as migrações e reserve uma janela de manutenção.':'A troca alcança as interfaces vinculadas incluídas no manifesto.'
    const install=()=>modal('Instalar versão '+r.version,[
      strong(swap),badge(scope),note(impact),p(r.impact),
      full&&small('Arquivos Python • '+fmt(r.backend_files)+'   |   Migrações do backend • '+fmt(r.backend_migrations.length)),
      full&&r.backend_migrations.length>0&&details('Migrações do backend',r.backend_migrations),
      digestLine('SHA-256 do ZIP confirmado na prévia',hash),small(trust),
      p('O serviço fará um backup antes da troca. '+backupScope(s)),
      small('Se a conexão cair, consulte a versão ativa e o histórico antes de tentar novamente. A publicação do Gestor React no domínio exige outra operação.')
    ],'Confirmar',async()=>{
      await unchangedRelease(s)
      return change('upgrade.install',archive,'Instalação processada. Confira a versão, o backup e o histórico. Reabra a versão ativa para usar a atualização.',hash,r.version)
    })
    tell(message,'Assinatura, integridade e compatibilidade verificadas pelo serviço. Confira o conteúdo antes de instalar.','success')
    preview.append(title('Versão '+r.version),row(badge(scope,full?'warn':'good'),badge('Mínima • '+r.minimum),
      r.format!=null&&badge('Formato '+r.format)),strong(swap),box('pre',r.notes),note(r.impact),p(impact),
      small('Tamanho descompactado • '+fmt(r.size)+' bytes'+(full?'   |   Arquivos Python • '+fmt(r.backend_files):'')),
      digestLine('SHA-256 do pacote',hash),small(trust),details('Arquivos',r.files),details('Migrações do catálogo',r.migrations))
    if(full)preview.append(details('Migrações do backend',r.backend_migrations))
    if(full&&s.backend_enabled!==true){
      preview.append(note('A atualização dos módulos Python precisa estar habilitada no serviço. Solicite a conferência da instalação pelo operador.'))
      return
    }
    preview.append(row(btn('Instalar versão',install,'primary','upload')))
  })
  return panel(title('Importar atualização'),form)
}
api('auth.me').then(identity=>{me=identity;shell()}).catch(e=>login(e.status===401||e.status===403?'':e.message))

// Conteúdo editorial autorizado. Os arquivos PNG são gerados pelo serviço do Gestor.
function contentPage(){
  if(!owner())return [empty('Acesso restrito ao proprietário.')]
  const types=[['jogos','Jogos do dia'],['placar','Placares'],['tabela','Classificação'],['ufc','UFC'],['filmes_series','Filmes e séries']]
  const companyField=select('company_id','Empresa',companiesOptions(false),'',true)
  const kindField=select('kind','Categoria',types,'jogos',true)
  const get=(field,selector='input,select,textarea')=>field.querySelector(selector)
  const c=get(companyField), k=get(kindField)
  const titleField=input('title','Título','',{required:true,maxlength:44})
  const subtitleField=input('subtitle','Data, competição ou edição','',{maxlength:100})
  const bodyField=text('lines','Itens do banner','',true)
  get(bodyField).rows=10
  const fileField=input('logo','Logotipo opcional','',{type:'file',accept:'image/png,image/jpeg'},'PNG ou JPEG de até 1 MiB.')
  const consent=toggle('authorized','Tenho autorização para usar estes textos e imagens',false)
  const palette=select('palette','Cores',[['verde','Verde e grafite'],['azul','Azul e gelo'],['vinho','Vinho e creme']],'verde')
  const source=stack(), preview=stack(), msg=feedback(), result=feedback()
  const fetchForm=h('form',{class:'form'},box('fields',companyField,kindField),source,msg)
  const renderForm=h('form',{class:'form'},box('fields',titleField,subtitleField),bodyField,
    small('Uma linha por item. Separe o título dos detalhes com |. Até 40 itens, com 8 por imagem.'),
    box('fields',palette,fileField),consent,h('button',{type:'submit',class:'primary'},'Gerar prévia em PNG'),result)
  const current=()=>data.companies.find(item=>item.id===c.value)
  const scope=()=>{
    const co=current()
    if(!co)throw Error('Selecione uma empresa.')
    return {company_id:co.id,generation:co.generation,kind:k.value}
  }
  let generation=0
  function invalidate(){generation++;preview.replaceChildren();result.replaceChildren()}
  function reset(){
    invalidate();msg.replaceChildren();source.replaceChildren()
    get(titleField).value=types.find(([id])=>id===k.value)[1]
    get(subtitleField).value='';get(bodyField).value='';get(fileField).value='';get(consent).checked=false
    if(!c.value){source.append(note('Escolha a empresa para preparar o material.'));return}
    if(['ufc','filmes_series'].includes(k.value)){
      source.append(note('Insira abaixo os eventos ou lançamentos confirmados por uma fonte autorizada.'));return
    }
    const config=data.integrations.find(x=>x.company_id===c.value&&x.provider==='api_football'&&x.enabled)?.config
    if(!config?.season||!config?.leagues||!config?.timezone){
      source.append(note('Para consultar futebol, habilite a API-Football desta empresa em Integrações. Informe temporada, IDs de ligas e fuso horário. A edição manual está disponível.'));return
    }
    const ids=[...new Set(config.leagues.split(/[,;\s]+/).filter(v=>/^\d+$/.test(v)))]
    const day=new Intl.DateTimeFormat('sv-SE',{timeZone:config.timezone}).format(new Date())
    source.append(note('API-Football · Temporada '+config.season+' · '+config.timezone),
      box('fields',select('league','Liga autorizada',ids.map(id=>[id,id]),ids[0],true),
        k.value==='tabela'?small('A classificação corresponde à consulta atual.'):input('day','Dia dos jogos',day,{type:'date',required:true})),
      small('A consulta pode consumir a cota da empresa e substitui os itens em edição.'),
      h('button',{type:'submit'},'Consultar API-Football'))
  }
  c.onchange=reset;k.onchange=reset;reset()
  renderForm.addEventListener('input',invalidate)
  fetchForm.addEventListener('input',()=>{invalidate();msg.replaceChildren()})
  formRun(fetchForm,msg,async v=>{
    if(!v.league)throw Error('Escolha uma liga configurada.')
    invalidate()
    const ticket=generation
    const r=await write('content.fetch',{...scope(),league:Number(v.league),...(v.day?{day:v.day}:{})})
    if(ticket!==generation)throw Error('O formulário mudou. Consulte a fonte novamente para substituir os itens.')
    get(bodyField).value=r.items.map(item=>item.title+(item.detail?' | '+item.detail:'')).join('\n')
    get(subtitleField).value=r.subtitle
    get(consent).checked=false
    tell(msg,r.items.length+' itens carregados · '+date(r.fetched_at)+(r.cached?' · Consulta em cache':'')+(r.truncated?' · Lista limitada pela configuração.':'')+' Revise o conteúdo antes de gerar a arte.','success')
  })
  formRun(renderForm,result,async v=>{
    invalidate()
    if(!v.authorized)throw Error('Confirme a autorização de uso do conteúdo.')
    const ticket=generation, target=scope(), f=get(fileField).files[0]
    let logo=''
    if(f){
      if(f.size>1048576||!['image/png','image/jpeg'].includes(f.type))throw Error('Use um PNG ou JPEG de até 1 MiB.')
      logo=await new Promise((resolve,reject)=>{
        const reader=new FileReader()
        reader.onload=()=>resolve(String(reader.result).split(',')[1])
        reader.onerror=()=>reject(Error('Falha ao ler o logotipo.'))
        reader.readAsDataURL(f)
      })
    }
    if(ticket!==generation)return
    const r=await write('content.render',{...target,title:v.title,subtitle:v.subtitle,lines:v.lines,palette:v.palette,logo,authorized:true})
    if(ticket!==generation)return
    preview.replaceChildren(...r.images.map((png,i)=>{
      const src='data:image/png;base64,'+png
      return panel(h('img',{src,class:'content-preview',alt:'Prévia de '+v.title+', página '+(i+1)}),
        h('a',{href:src,download:target.kind+'-'+(i+1)+'.png',class:'content-download'},'Baixar PNG '+(i+1)+' de '+r.images.length))
    }))
    tell(result,'Arte gerada em 1080 × 1350 px. Nenhuma publicação foi enviada.','success')
  })
  return [head('Central de conteúdo','Consulte jogos, revise os textos e exporte os banners da empresa.'),
    panel(title('Fonte e edição'),fetchForm),panel(title('Personalização'),renderForm),preview]
}
