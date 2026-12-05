"""Transferências de homologação. SQLite somente em memória, uma árvore por instância."""
import sqlite3
from threading import RLock
from dataclasses import dataclass
from .arvore import identificador
from .calculos import inteiro


@dataclass(frozen=True)
class Movimento:
    chave: str
    origem: str
    destino: str
    quantidade: int
    debito: int
    saldo_origem: int
    saldo_destino: int


class RazaoLocal:
    """Recebe um retrato autorizado. Não expor como rota sem resolver sessão e revalidar."""
    def __init__(self, arvore, saldos, *, minimo_centesimos):
        if set(saldos) != set(arvore.itens):
            raise ValueError("Saldos não correspondem à árvore")
        self._minimo = inteiro(minimo_centesimos)
        self._arvore = arvore
        self._lock = RLock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        self._db.executescript("""
            CREATE TABLE conta (id TEXT PRIMARY KEY, saldo INTEGER NOT NULL CHECK(saldo>=0));
            CREATE TABLE movimento (
                chave TEXT PRIMARY KEY, origem TEXT NOT NULL, destino TEXT NOT NULL,
                quantidade INTEGER NOT NULL CHECK(quantidade>0), debito INTEGER NOT NULL,
                saldo_origem INTEGER NOT NULL, saldo_destino INTEGER NOT NULL,
                instante TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CHECK(origem<>destino AND (debito=0 OR debito=quantidade))
            );
        """)
        self._db.executemany("INSERT INTO conta VALUES(?,?)",
                             [(i, inteiro(v)) for i, v in saldos.items()])

    def fechar(self):
        with self._lock:
            self._db.close()

    def _saldo(self, i):
        return self._db.execute("SELECT saldo FROM conta WHERE id=?", (i,)).fetchone()[0]

    def saldo(self, ator, alvo):
        self._arvore.autorizar(ator, alvo,
            {"credits.view_any", "credits.view_own"} if alvo == ator else {"credits.view_any"},
            proprio=True)
        with self._lock:
            return self._saldo(alvo)

    def transferir(self, ator, destino, quantidade, chave):
        identificador(chave)
        inteiro(quantidade, max(1, self._minimo))
        a = self._arvore
        a.autorizar(ator, destino, {"credits.sell", "credits.transfer", "credits.infinite"})
        if a.bloqueios[destino] or "credits.infinite" in a.itens[destino].permissoes:
            raise PermissionError("Destino bloqueado ou sem necessidade de recarga")
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                anterior = self._db.execute(
                    """SELECT chave,origem,destino,quantidade,debito,saldo_origem,saldo_destino
                       FROM movimento WHERE chave=?""", (chave,)).fetchone()
                if anterior:
                    if anterior[1:4] != (ator, destino, quantidade):
                        raise ValueError("Chave já vinculada a outra operação")
                    resultado = Movimento(*anterior)
                else:
                    debito = 0 if "credits.infinite" in a.itens[ator].permissoes else quantidade
                    origem = inteiro(self._saldo(ator) - debito)
                    novo_destino = inteiro(self._saldo(destino) + quantidade)
                    self._db.executemany("UPDATE conta SET saldo=? WHERE id=?",
                                         [(origem, ator), (novo_destino, destino)])
                    campos = (chave, ator, destino, quantidade, debito, origem, novo_destino)
                    self._db.execute("""INSERT INTO movimento
                        (chave,origem,destino,quantidade,debito,saldo_origem,saldo_destino)
                        VALUES(?,?,?,?,?,?,?)""", campos)
                    resultado = Movimento(*campos)
                self._db.commit()
                return resultado
            except BaseException:
                self._db.rollback()
                raise
