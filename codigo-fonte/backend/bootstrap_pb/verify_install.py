"""Ensaio efêmero. Não passa pelo servidor da instalação do operador."""
import argparse
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time

from install import HERE, InstallError, binary_path, install, require


def expect_refusal(operation):
    try:
        operation()
    except InstallError:
        return
    raise InstallError('Era esperada uma recusa.')


def request(port,method,path,payload=None,token=None):
    connection = http.client.HTTPConnection('127.0.0.1',port,timeout=2)
    try:
        body = json.dumps(payload) if payload else None
        headers = {'Content-Type':'application/json'}
        if token:
            headers['Authorization'] = token
        connection.request(method,path,body,headers)
        response = connection.getresponse()
        require(response.status==200,'Falha na verificação HTTP local.')
        return json.loads(response.read(65536))
    finally:
        connection.close()


def react_login(port,email,password,local_lists):
    from playwright.sync_api import sync_playwright
    from urllib.parse import urlsplit
    origin = f'http://127.0.0.1:{port}'
    blocked,failures,errors,reads = [],[],[],[]
    def log_response(r):
        route = urlsplit(r.url).path
        if route in ('/backend/v1/xui/clients','/backend/v1/xui/plans','/backend/v1/xui/panels'):
            media = r.headers.get('content-type','').split(';')[0]
            reads.append(f'{route} {r.status} {media}')
        if r.status>=400:
            path = urlsplit(r.url).path
            # Somente nomes fixos de módulos. Omitir parâmetros e quaisquer valores de identidade.
            if not path.startswith(('/api/xui/','/backend/v1/xui/','/api/gestor/')):
                path = 'outra rota'
            else:
                path = '/'.join(x if x in ('','api','xui','backend','v1','gestor','clients','plans','panels','native','list','quick-trial') else '*' for x in path.split('/'))
            failures.append(f'{r.status} {path}')
    def restrict(route):
        u = urlsplit(route.request.url)
        if u.scheme=='http' and u.netloc==f'127.0.0.1:{port}':
            route.continue_()
        else:
            blocked.append(True)
            route.abort()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM'),headless=True,
                  args=['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        try:
            result = []
            for width,height in ((1350,940),(390,844)):
                context = browser.new_context(viewport={'width':width,'height':height},service_workers='block')
                context.route('**/*',restrict)
                context.route_web_socket('**/*',lambda ws:ws.close())
                page = context.new_page()
                page.set_default_timeout(10000)
                page.on('pageerror',lambda _e:errors.append(True))
                page.on('response',log_response)
                page.goto(origin+'/login')
                page.locator('#email').fill(email)
                page.locator('#password').fill(password)
                with page.expect_response(lambda r:urlsplit(r.url).path=='/api/collections/users/auth-with-password') as response:
                    page.get_by_role('button',name='Entrar no painel').click()
                require(response.value.status==200,'Login React não confirmado.')
                page.get_by_role('heading',name='Dashboard',exact=True).wait_for()
                page.get_by_text('Últimos Pix',exact=True).wait_for()
                if local_lists:
                    page.get_by_text('A cobertura do servidor remoto não foi confirmada.',exact=False).wait_for()
                    page.get_by_text('Não foi possível carregar os planos de teste.',exact=False).wait_for()
                else:
                    page.get_by_text('Não foi possível consultar a base de clientes.',exact=True).wait_for()
                require(page.get_by_text('Últimos Pix',exact=True).count()==1,'Quadro Pix duplicado.')
                page.reload()
                page.get_by_role('heading',name='Dashboard',exact=True).wait_for()
                if local_lists:
                    page.get_by_text('A cobertura do servidor remoto não foi confirmada.',exact=False).wait_for()
                    page.get_by_text('Não foi possível carregar os planos de teste.',exact=False).wait_for()
                else:
                    page.get_by_text('Não foi possível consultar a base de clientes.',exact=True).wait_for()
                if width>1000:
                    page.get_by_role('button',name='Sair da sessão administrativa').click()
                    page.locator('#email').wait_for()
                context.close()
                result.append(f'{width}x{height}')
            require(not errors,'Erro JavaScript ao abrir a interface.')
            if local_lists:
                for name in ('clients','plans'):
                    require('/backend/v1/xui/'+name+' 200 application/json' in reads,'Leitura do painel não confirmada.')
            return dict(chromium=browser.version,login_painel_e_recarga=result,logout_desktop='ok',
                        quadro_pix_unico=True,lista_local_disponivel=local_lists,
                        teste_rapido='indisponível' if local_lists else 'não aferido',
                        respostas_xui_observadas=sorted(set(reads)),
                        requisicoes_externas_bloqueadas=len(blocked),respostas_http_de_erro=sorted(failures),
                        erros_javascript=len(errors))
        finally:
            browser.close()


def local_login(pb,tmp,db,email,password,frontend,local_lists):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        port = s.getsockname()[1]
    empty = tmp/'empty'
    empty.mkdir()
    command = [str(pb),'serve','--http',f'127.0.0.1:{port}','--dir',str(db),
               '--hooksDir',str(db/'read_hooks' if local_lists else empty),'--migrationsDir',str(empty),'--publicDir',str(frontend or empty),
               '--automigrate=false','--hooksWatch=false']
    proc = subprocess.Popen(command,cwd=tmp,env={'HOME':str(tmp),'TMPDIR':str(tmp)},
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            require(proc.poll() is None,'Servidor de ensaio não iniciou.')
            try:
                request(port,'GET','/api/health')
                break
            except OSError:
                time.sleep(.05)
        else:
            raise InstallError('Tempo de inicialização excedido.')
        require(proc.poll() is None,'Servidor local indisponível.')
        response = request(port,'POST','/api/collections/users/auth-with-password',
                           dict(identity=email,password=password))
        require(response.get('record',{}).get('email')==email and bool(response.get('token')),
                'Login local não confirmado.')
        result = {}
        if local_lists:
            for name,code in [('clients','XUI_CLIENTS_OK'),('plans','XUI_PLANS_OK')]:
                page = request(port,'POST','/backend/v1/xui/'+name,
                               dict(action='list',limit=100,offset=0),response['token'])
                require(page.get('success') is True and page.get('code')==code and
                        page.get('records')==[] and page.get('count')==0,
                        'Listagem local não confirmada.')
                result[name] = dict(http=200,registros=0)
        if frontend:
            result['react'] = react_login(port,email,password,local_lists)
        return result
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def run(binary,migrations,frontend=None,local_lists=False):
    pb = binary_path(binary)
    with tempfile.TemporaryDirectory(prefix='gestor-pb-test-') as d:
        tmp = Path(d)
        email = secrets.token_hex(12)+'@example.invalid'
        password = secrets.token_urlsafe(30)
        target = tmp/'data'
        report = install(pb,target,email,password,migrations,local_lists)
        expect_refusal(lambda:install(pb,target,email,password,migrations))
        changed = tmp/'changed'
        shutil.copytree(migrations,changed)
        next(changed.glob('*.js')).write_text('// Revisão diferente')
        expect_refusal(lambda:install(pb,tmp/'rejected',email,password,changed))
        require(not (tmp/'rejected').exists(),'Falha deixou destino parcial.')
        report.update(local_login(pb,tmp,target,email,password,frontend,local_lists))
        report.update(reaplicacao_sem_auxiliar='ok',destino_existente_recusado=True,
                      migracao_divergente_recusada=True,saude_http_local='ok',login_local='ok',
                      hooks_do_projeto_carregados=local_lists)
        return report


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--binary',type=Path,required=True)
    p.add_argument('--migrations',type=Path,default=HERE.parent/'migrations')
    p.add_argument('--frontend',type=lambda value:Path(value).resolve())
    p.add_argument('--local-lists',action='store_true')
    a = p.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(run(a.binary,a.migrations,a.frontend,a.local_lists),ensure_ascii=False,indent=2))
    except InstallError as e:
        p.exit(2,str(e)+'\n')
    except Exception:
        p.exit(2,'Ensaio interrompido sem confirmação. Confira os requisitos locais.\n')
