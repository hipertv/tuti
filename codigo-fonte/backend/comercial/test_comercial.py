import unittest
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timezone
from .arvore import Arvore, Revenda, Linha, uso
from .calculos import (Plano, mensalidade, recarga, proximo_vencimento, primeiro_vencimento,
                       preco_saas, abatimento_indicacao, total_pacote, MAX)
from .razao import RazaoLocal


def previa(**mudancas):
    p = dict(empresa='a', titular='raiz', habilitada=True, completo=True, conexoes=3,
             modalidade='connection', centavos=350, adicional=120, minimo=5)
    return mensalidade(**(p | mudancas))


class Calculos(unittest.TestCase):
    def test_mensalidade(self):
        self.assertEqual(previa().total_centavos, 1870)
        self.assertEqual(previa(modalidade='fixed').total_centavos, 470)
        self.assertEqual(previa(conexoes=0, minimo=0).total_centavos, 120)

    def test_plano(self):
        plano = Plano('a', 'raiz', 'p', 'connection', 200, 1, 2)
        cobrar = lambda p: previa(modalidade='plan', plano_id='p', plano=p)
        self.assertEqual(cobrar(plano).total_centavos, 520)
        self.assertEqual(cobrar(replace(plano, maximo=0)).quantidade, 3)
        self.assertEqual(cobrar(replace(plano, modalidade='fixed')).total_centavos, 320)
        for p in [None, replace(plano, ativo=False), replace(plano, empresa='b'),
                  replace(plano, titular='outra'), replace(plano, id='outro'),
                  replace(plano, minimo=3), replace(plano, modalidade='plan')]:
            self.assertRaises(ValueError, cobrar, p)

    def test_rejeicoes(self):
        for kw in [dict(completo=False),dict(habilitada=False),dict(conexoes=True),
                   dict(centavos=2.1),dict(centavos=MAX),dict(minimo=-1),dict(adicional=-1)]:
            self.assertRaises(ValueError, previa, **kw)

    def test_recarga(self):
        self.assertEqual(recarga(1015, 10, 'difference'), 1015)
        self.assertEqual(recarga(950, 10, 'difference'), 1000)
        self.assertEqual(recarga(1015, 10, 'add'), 2015)
        self.assertEqual(recarga(1015, 0, 'add'), 1015)
        self.assertRaises(ValueError, recarga, 0, 0.5, 'add')
        self.assertRaises(ValueError, recarga, 0, 1, 'outro')

    def test_datas(self):
        hoje = date(2028, 2, 28)
        self.assertEqual(proximo_vencimento(hoje, date(2027, 1, 1), 1), date(2028, 2, 29))
        self.assertEqual(proximo_vencimento(hoje, date(2028, 3, 30), 2), date(2028, 4, 1))
        agora = datetime(2028, 12, 28, 23, 30, tzinfo=timezone.utc)
        self.assertEqual(primeiro_vencimento(agora, 28, 2), date(2029, 1, 28))
        self.assertEqual(primeiro_vencimento(agora.replace(minute=29), 28, 2), agora.date())
        self.assertEqual(primeiro_vencimento(agora, 0, 2), date(2028, 12, 30))
        self.assertRaises(ValueError, primeiro_vencimento, agora, 29, 2)

    def test_descontos_e_pacotes(self):
        self.assertEqual(preco_saas(101, 50), 51)
        self.assertEqual(abatimento_indicacao(110, 120, True), 10)
        self.assertEqual(abatimento_indicacao(51, 100, True), 0)
        self.assertEqual(abatimento_indicacao(500, 100, False), 0)
        self.assertEqual(total_pacote(50000, 125), 6250000)
        self.assertRaises(ValueError, preco_saas, 99, 0)
        self.assertRaises(ValueError, preco_saas, 100, 51)


def registros():
    p = frozenset({'credits.transfer', 'credits.view_any', 'resellers.block',
                   'resellers.unblock', 'resellers.edit_master'})
    s = frozenset({'s'})
    return [Revenda('a','r',None,False,p,s), Revenda('a','f','r',False,p,s),
            Revenda('a','n','f',False,frozenset(),s), Revenda('a','viz','r')]


class Escopo(unittest.TestCase):
    def test_integridade(self):
        r, f, n, v = registros()
        for rows in [[r, r], [f], [r, replace(f, empresa='b')], [r,replace(f, superior='n'),n],
                     [r,replace(f, servidores=frozenset({'novo'}))]]:
            self.assertRaises(ValueError, Arvore, 'a', rows)

    def test_bloqueio(self):
        a = Arvore('a', registros())
        a = a.alterar_bloqueio('f','n',True).alterar_bloqueio('r','f',True)
        self.assertTrue(a.bloqueios['n'])
        self.assertRaises(PermissionError, a.alterar_bloqueio, 'f','n',False)
        a = a.alterar_bloqueio('r','f',False)
        self.assertTrue(a.bloqueios['n'])
        self.assertFalse(a.bloqueios['f'])

    def test_movimento_e_servidor(self):
        a = Arvore('a', registros())
        self.assertRaises(ValueError, a.mover,'r','f','n')
        self.assertRaises(PermissionError, a.mover,'f','n','viz')
        self.assertRaises(ValueError, a.mover,'r','n','viz')
        self.assertEqual(a.mover('r','n','r').itens['n'].superior, 'r')
        self.assertRaises(PermissionError, a.autorizar,'r','viz',{'credits.transfer'}, servidor='s')
        a.autorizar('f','n',{'credits.transfer'}, servidor='s')

    def test_uso(self):
        a = Arvore('a', registros())
        linhas = [Linha('a','1','f',2,False,True,100), Linha('a','2','n',5,False,False,101),
                  Linha('a','3','viz',10,False,True,105), Linha('a','4','n',20,True,True,103)]
        def contar(l, c='estado', completo=True):
            return uso(a,'f',l,completo=completo,criterio=c,agora_epoch=100)
        self.assertEqual(contar(linhas), (2,1))
        self.assertEqual(contar(linhas,'validade'), (5,1))
        self.assertRaises(ValueError, contar, linhas+linhas)
        self.assertRaises(ValueError, contar, [replace(linhas[0],empresa='b')])
        self.assertRaises(ValueError, contar, linhas, completo=False)
        self.assertRaises(ValueError, contar, [replace(linhas[0],vence_epoch=None)], 'validade')


class Transferencias(unittest.TestCase):
    def criar(self, rows=None):
        r = RazaoLocal(Arvore('a', rows or registros()), {'r':1000,'f':100,'n':0,'viz':0},
                       minimo_centesimos=100)
        self.addCleanup(r.fechar)
        return r

    def test_concorrencia_mesma_ordem(self):
        r = self.criar()
        with ThreadPoolExecutor(max_workers=8) as ex:
            respostas = list(ex.map(lambda _: r.transferir('r','n',250,'pedido'), range(64)))
        self.assertEqual(len(set(respostas)), 1)
        self.assertEqual((r.saldo('r','r'),r.saldo('r','n')), (750,250))
        self.assertRaises(ValueError, r.transferir,'r','n',249,'pedido')
        self.assertRaises(ValueError, r.transferir,'r','f',250,'pedido')

    def test_concorrencia_saldo(self):
        r = self.criar()
        def transferir(i):
            try:
                r.transferir('r','n',100,str(i))
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(max_workers=8) as ex:
            self.assertEqual(sum(ex.map(transferir, range(32))), 10)
        self.assertEqual((r.saldo('r','r'),r.saldo('r','n')), (0,1000))

    def test_reversao_transacional(self):
        r = self.criar()
        r._db.execute("""CREATE TRIGGER falha BEFORE INSERT ON movimento
                        BEGIN SELECT RAISE(ABORT,'falha de registro'); END""")
        self.assertRaises(sqlite3.IntegrityError, r.transferir,'r','n',100,'k')
        self.assertEqual((r.saldo('r','r'),r.saldo('r','n')), (1000,0))

    def test_negativas(self):
        r = self.criar()
        self.assertRaises(PermissionError, r.transferir,'f','viz',100,'k')
        self.assertRaises(PermissionError, r.transferir,'r','r',100,'k')
        self.assertRaises(PermissionError, r.saldo,'f','r')
        self.assertRaises(PermissionError, r.saldo,'n','n')
        self.assertRaises(ValueError, r.transferir,'r','n',99,'k')
        self.assertRaises(ValueError, r.transferir,'r','n',1001,'k')
        self.assertEqual(r.saldo('r','r'),1000)

    def test_ilimitado(self):
        rows = registros()
        rows[1] = replace(rows[1],permissoes=rows[1].permissoes | {'credits.infinite'})
        r = self.criar(rows)
        self.assertRaises(PermissionError, r.transferir,'r','f',100,'k')
        mov = r.transferir('f','n',50000,'outro')
        self.assertEqual((mov.debito,mov.saldo_origem,mov.saldo_destino), (0,100,50000))
