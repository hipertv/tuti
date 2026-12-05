"""Conteúdo do Superadmin. O roteador exige proprietário global com autenticação recente."""
import base64
import hashlib
import hmac
import http.client
import io
import json
import re
import ssl
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import date, datetime
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import saas

ACTIONS = frozenset({'content.fetch', 'content.render'})
KINDS = ('jogos','placar','tabela','ufc','filmes_series')
HOST = 'v3.football.api-sports.io'
MAX_RESPONSE = 2 * 1024 * 1024
PALETTES = {
    'verde': ('#102620','#18392E','#A1F479','#F6FFF7','#C2DFCE'),
    'azul': ('#10203D','#203355','#79D7FF','#F2FBFF','#C6D6ED'),
    'vinho': ('#38192B','#502639','#FFC791','#FFF4E5','#EFCBD0'),
}
_cache = OrderedDict()
_locks = [threading.Lock() for _ in range(16)]
_cache_lock = threading.Lock()


class ContentError(ValueError):
    """Somente mensagens públicas, sem dados da integração."""


def check(ok, msg='Confira os campos de conteúdo.'):
    if not ok:
        raise ContentError(msg)


def label(s, limit, optional=False):
    check(type(s) is str and len(s) <= limit and (optional or s.strip()) and
          not any(unicodedata.category(c).startswith('C') for c in s),
          f'Confira os textos. Este campo aceita até {limit} caracteres legíveis.')
    return unicodedata.normalize('NFC',s.strip())


def number(n, low=0, high=99999999):
    check(type(n) is int and low <= n <= high)
    return n


def authorize(db, company, generation):
    check(company and saas.license_state(db,company,generation)['allowed'],
          'Licença indisponível ou alterada. Atualize o painel.')


def transport(path, params, secret):
    # Endereço fixo. Não segue redirecionamentos nem acessa URLs vindas do provedor.
    con = http.client.HTTPSConnection(HOST, timeout=12, context=ssl.create_default_context())
    try:
        con.request('GET','/'+path+'?'+urlencode(params),headers={
            'x-apisports-key':secret,'Accept':'application/json','Accept-Encoding':'identity'})
        response = con.getresponse()
        check(response.status == 200,'A API-Football não confirmou a consulta. Confira a integração e a cota.')
        raw = response.read(MAX_RESPONSE+1)
        check(len(raw) <= MAX_RESPONSE,'A resposta da liga ultrapassou o limite de leitura.')
        return json.loads(raw)
    except ContentError:
        raise
    except Exception:
        raise ContentError('A consulta à API-Football falhou. Nenhum resultado foi confirmado.') from None
    finally:
        con.close()


def source_label(s):
    return label(s,75).replace('|','/')


def parse(payload, kind, league, season, tz, day):
    check(isinstance(payload,dict) and not payload.get('errors') and isinstance(payload.get('response'),list),
          'Resposta indisponível. Confira a assinatura esportiva e a cota.')
    rows = []
    for obj in payload['response']:
        info = obj['league']
        check(info['id'] == league and info['season'] == season,'Liga ou temporada divergente.')
        if kind == 'tabela':
            for group in info['standings']:
                for team in group:
                    rank = number(team['rank'],1)
                    title = f"{rank}. {source_label(team['team']['name'])}"
                    detail = f"{number(team['points'],-999)} pts   ·   {number(team['all']['played'])} jogos   ·   saldo {number(team['goalsDiff'],-9999):+d}"
                    if team.get('group'):
                        detail = source_label(team['group'])+'   ·   '+detail
                    rows.append({'title':title,'detail':detail})
            continue
        fixture = obj['fixture']
        status = source_label(fixture['status']['short'])
        when = datetime.fromisoformat(fixture['date'].replace('Z','+00:00'))
        check(when.utcoffset() is not None,'O horário recebido não informa o fuso.')
        local = when.astimezone(tz)
        check(local.date() == day,'A data dos jogos diverge do dia solicitado.')
        title = source_label(obj['teams']['home']['name'])+' × '+source_label(obj['teams']['away']['name'])
        if kind == 'placar':
            if status in ('NS','TBD','PST','CANC','SUSP'):
                continue
            home, away = obj['goals']['home'], obj['goals']['away']
            if home is None or away is None:
                continue
            detail = f'{number(home)} × {number(away)}   ·   {status}'
        else:
            detail = local.strftime('%Hh%M')+'   ·   '+status
        rows.append({'title':title,'detail':detail})
    return rows


def fetch(db,key,company,generation,d):
    check(set(d) <= {'company_id','generation','kind','league','day'})
    kind = d['kind']
    check(kind in KINDS[:3])
    league = number(d['league'],1)
    try:
        integration = saas.get_integration(db,key,company,'api_football')
        cfg, secret = integration['config'],integration['secret']
        check(cfg.get('url','').rstrip('/') in ('','https://'+HOST),
              'Use o endereço padrão da API-Football ou deixe a URL vazia.')
        allowed = {int(x) for x in re.split(r'[,;\s]+',cfg['leagues']) if x}
        check(league in allowed,'Liga não autorizada para esta empresa.')
        season = number(int(cfg['season']),2000,2099)
        tz = ZoneInfo(cfg['timezone'])
        limit = number(int(cfg.get('limit','40')),1,40)
        check(secret.isascii() and secret.isprintable())
    except ContentError:
        raise
    except Exception:
        raise ContentError('Habilite a API-Football desta empresa com temporada, ligas, fuso e limite de 1 a 40.') from None

    path = 'standings' if kind == 'tabela' else 'fixtures'
    params = {'league':league,'season':season}
    day = None
    if path == 'fixtures':
        day = date.fromisoformat(d['day'])
        check(day.isoformat() == d['day'])
        params.update(date=d['day'],timezone=tz.key)
    else:
        check('day' not in d,'A classificação se refere à temporada atual da consulta.')
    # Uma troca de empresa, geração ou credencial invalida a chave de cache.
    fingerprint = hmac.digest(key,json.dumps(
        [company,generation,kind,params,limit,tz.key,secret],sort_keys=True).encode(),'sha256')
    with _locks[fingerprint[0] % len(_locks)]:
        # O pedido pode ter esperado outra consulta. Revalidar antes do cache e do envio.
        authorize(db,company,generation)
        check(saas.get_integration(db,key,company,'api_football') == integration,
              'A integração mudou durante a consulta. Confira as configurações.')
        with _cache_lock:
            cached = _cache.get(fingerprint)
        if cached and time.monotonic()-cached[0] < 120:
            return dict(json.loads(cached[1]),cached=True)
        payload = transport(path,params,secret)
        try:
            rows = parse(payload,kind,league,season,tz,day)
        except ContentError:
            raise
        except Exception:
            raise ContentError('A resposta esportiva está incompleta ou em formato inesperado.') from None
        check(rows,'Não há itens confirmados para esta seleção.')
        now = int(time.time())
        stamp = day or datetime.fromtimestamp(now,tz).date()
        caption = f"Liga {league}   ·   {season}   ·   {stamp:%d/%m/%Y}   ·   {tz.key}"
        result = dict(items=rows[:limit],subtitle=caption,fetched_at=now,cached=False,
                      truncated=len(rows)>limit or payload.get('paging',{}).get('total',1)>1)
        check(saas.get_integration(db,key,company,'api_football') == integration,
              'A integração mudou durante a consulta. Confira as configurações.')
        encoded = json.dumps(result,ensure_ascii=False)
        check(secret not in encoded,'Resposta esportiva indisponível.')
        with _cache_lock:
            _cache[fingerprint] = (time.monotonic(),encoded)
            while len(_cache)>128:
                _cache.popitem(last=False)
        return result


def logo_image(encoded):
    if encoded == '':
        return None
    try:
        check(type(encoded) is str and len(encoded)<=1398104)
        raw = base64.b64decode(encoded,validate=True)
        check(0<len(raw)<=1048576)
        with Image.open(io.BytesIO(raw),formats=['PNG','JPEG']) as im:
            check(im.width<=2048 and im.height<=2048 and getattr(im,'n_frames',1)==1)
            logo = ImageOps.exif_transpose(im).convert('RGBA')
            logo.thumbnail((168,105),Image.Resampling.LANCZOS)
            return logo
    except Exception:
        raise ContentError('Use logotipo estático PNG ou JPEG de até 1 MiB e 2048 px por lado.') from None


def font(size,bold=False):
    name = 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf'
    try:
        return ImageFont.truetype(name,size=size)
    except OSError:
        raise ContentError('As fontes DejaVu Sans precisam estar instaladas no serviço.') from None


def fit(draw,xy,text,width,size,color,bold=False):
    for n in range(size,17,-1):
        f = font(n,bold)
        bounds = draw.textbbox((0,0),text,font=f)
        if bounds[2]-bounds[0] <= width and bounds[3]-bounds[1] <= size+4:
            draw.text(xy,text,font=f,fill=color,anchor='lt')
            return
    raise ContentError('Reduza o comprimento dos textos para caberem na arte.')


def wrapped(draw,text,width,size,bold,maximum):
    if not text:
        return [],None,0
    for n in range(size,17,-1):
        f = font(n,bold)
        lines = []
        line = ''
        for word in text.split():
            candidate = (line+' '+word).strip()
            if line and draw.textlength(candidate,font=f)>width:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        if len(lines)>1 and len(lines[-1])<5 and n>24:
            continue
        if len(lines)<=maximum and all(draw.textlength(x,font=f)<=width for x in lines):
            return lines,f,n+10
    raise ContentError('Encurte o texto para caber na arte.')


def banner(rows,page,total,title,subtitle,brand,palette,logo):
    bg,card,accent,white,soft = PALETTES[palette]
    im = Image.new('RGB',(1080,1350),bg)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((60,61,88,89),radius=7,fill=accent)
    fit(draw,(106,62),brand,704,28,soft,True)
    if logo:
        im.paste(logo,(1020-logo.width,30+(105-logo.height)//2),logo)
    fit(draw,(60,143),title,954,70,white,True)
    if subtitle:
        fit(draw,(62,239),subtitle,954,29,accent)
    draw.line((60,302,1020,302),fill=accent,width=3)
    count = len(rows)
    height = min(500, (930//count)-12)
    margin = (930-count*(height+12))//2
    if count<=3:
        for offset in range(0,900,48):
            draw.line((1020-offset,1234,1020,1234-offset),fill=card,width=3)
        draw.rectangle((1019,333,1021,1236),fill=bg)
    for i,(name,detail) in enumerate(rows):
        y = 332+margin+i*(height+12)
        draw.rounded_rectangle((60,y,1020,y+height),radius=20,fill=card)
        draw.rounded_rectangle((83,y+22,89,y+height-22),radius=3,fill=accent)
        if count<=4:
            main_size = {1:72,2:58,3:46,4:40}[count]
            main,f,step = wrapped(draw,name,866,main_size,True,3 if count==1 else 2)
            extra,g,step2 = wrapped(draw,detail,866,36 if count<=2 else 27,False,2)
            top = y+(height-len(main)*step-len(extra)*step2-10)//2+5
            for line in main:
                draw.text((111,top),line,font=f,fill=white,anchor='lt')
                top+=step
            for line in extra:
                draw.text((111,top+10),line,font=g,fill=accent,anchor='lt')
                top+=step2
        else:
            top = y+(height-(68 if detail else 35))//2
            fit(draw,(111,top),name,878,36,white,True)
            if detail:
                fit(draw,(111,top+45),detail,878,24,soft)
    draw.line((60,1270,1020,1270),fill=card,width=2)
    fit(draw,(60,1292),f'{page:02d} / {total:02d}',200,21,soft)
    out = io.BytesIO()
    im.save(out,format='PNG')
    return base64.b64encode(out.getvalue()).decode('ascii')


def render(company,d):
    check(set(d) <= {'company_id','generation','kind','authorized','title','subtitle','lines','palette','logo'})
    check(d.get('authorized') is True,'Confirme o direito de uso dos textos e imagens.')
    check(d['palette'] in PALETTES)
    title = label(d['title'],44)
    subtitle = label(d.get('subtitle',''),100,True)
    check(type(d['lines']) is str and len(d['lines'])<=12000)
    rows = []
    for line in d['lines'].splitlines():
        if line.strip():
            name, _, detail = line.partition('|')
            rows.append((label(name.strip(),160),label(detail.strip(),145,True)))
    check(1<=len(rows)<=40,'Informe entre 1 e 40 itens.')
    logo = logo_image(d.get('logo',''))
    pages = (len(rows)+7)//8
    return dict(images=[banner(rows[i:i+8],1+i//8,pages,title,subtitle,company.get('brand') or company['name'],d['palette'],logo)
                        for i in range(0,len(rows),8)])


def dispatch(db,key,actor,action,data,rid):
    """Chamado exclusivamente pela fronteira HTTP autenticada. Sem publicação ou gravação da arte."""
    try:
        check(action in ACTIONS and isinstance(data,dict))
        company_id = label(data['company_id'],160)
        generation = number(data['generation'],0,2**53-1)
        check(data['kind'] in KINDS)
        authorize(db,company_id,generation)
        result = (fetch(db,key,company_id,generation,data) if action == 'content.fetch'
                  else render(saas.company(db,company_id),data))
        authorize(db,company_id,generation)
        saas._event(db,actor,action,company_id,data['kind'])
        return result
    except ContentError:
        raise
    except (TypeError,ValueError,KeyError,OverflowError,AttributeError):
        raise ContentError('Confira a empresa e os campos da solicitação.') from None
