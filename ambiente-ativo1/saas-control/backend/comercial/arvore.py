"""Vínculos de uma empresa, com bloqueio individual e herdado separados."""
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from types import MappingProxyType
from .calculos import inteiro


def identificador(valor):
    if not isinstance(valor, str) or not valor.strip() or len(valor) > 160:
        raise ValueError("Identificador inválido")
    return valor


@dataclass(frozen=True)
class Revenda:
    empresa: str
    id: str
    superior: str | None
    bloqueada: bool = False
    permissoes: frozenset[str] = frozenset()
    servidores: frozenset[str] = frozenset()


class Arvore:
    def __init__(self, empresa, registros):
        self.empresa = identificador(empresa)
        itens, filhos = {}, defaultdict(list)
        for r in registros:
            if r.empresa != empresa or identificador(r.id) in itens:
                raise ValueError("Empresa divergente ou revenda repetida")
            if type(r.bloqueada) is not bool or any(
                type(v) is not frozenset or any(not identificador(s) for s in v)
                for v in (r.permissoes, r.servidores)
            ):
                raise ValueError("Atributos de acesso inválidos")
            itens[r.id] = r
            filhos[r.superior].append(r.id)
        for r in itens.values():
            if r.superior is not None and (r.superior not in itens or
                                          not r.servidores <= itens[r.superior].servidores):
                raise ValueError("Superior inválido ou servidores sem concessão")
        fila, bloqueios = deque(filhos[None]), {}
        while fila:
            i = fila.popleft()
            r = itens[i]
            bloqueios[i] = r.bloqueada or bloqueios.get(r.superior, False)
            fila.extend(filhos[i])
        if len(bloqueios) != len(itens):
            raise ValueError("Ciclo de hierarquia")
        self.itens = MappingProxyType(itens)
        self.bloqueios = MappingProxyType(bloqueios)
        self._filhos = {k: tuple(v) for k, v in filhos.items()}

    def ramo(self, raiz, *, incluir_raiz=True):
        if raiz not in self.itens:
            raise PermissionError("Ramo indisponível")
        fila = deque([raiz] if incluir_raiz else self._filhos.get(raiz, ()))
        while fila:
            i = fila.popleft()
            yield i
            fila.extend(self._filhos.get(i, ()))

    def autorizar(self, ator, alvo, permissoes, *, proprio=False, servidor=None):
        if (ator not in self.itens or alvo not in self.itens or self.bloqueios[ator]
                or not self.itens[ator].permissoes.intersection(permissoes)
                or alvo not in self.ramo(ator, incluir_raiz=proprio)
                or (servidor is not None and servidor not in self.itens[alvo].servidores)):
            raise PermissionError("Operação fora do escopo")

    def alterar_bloqueio(self, ator, alvo, bloquear):
        self.autorizar(ator, alvo, {"resellers.block" if bloquear else "resellers.unblock"})
        return Arvore(self.empresa, (replace(r, bloqueada=bloquear) if r.id == alvo else r
                                     for r in self.itens.values()))

    def mover(self, ator, alvo, superior):
        self.autorizar(ator, alvo, {"resellers.edit_master"})
        if superior not in self.ramo(ator) or self.bloqueios[superior]:
            raise PermissionError("Superior indisponível")
        # A nova árvore inteira é validada antes de retornar.
        return Arvore(self.empresa, (replace(r, superior=superior) if r.id == alvo else r
                                     for r in self.itens.values()))


@dataclass(frozen=True)
class Linha:
    empresa: str
    id: str
    revenda: str
    conexoes: int
    teste: bool
    ativa: bool
    vence_epoch: int | None = None


def uso(arvore, raiz, linhas, *, completo, criterio, agora_epoch):
    """Uso por estado ou validade já normalizada. Não escolhe política a partir de ID."""
    if completo is not True or criterio not in ("estado", "validade"):
        raise ValueError("Seleção incompleta ou política ausente")
    inteiro(agora_epoch)
    ramo = set(arvore.ramo(raiz))
    vistos = set()
    conexoes = ativos = 0
    for linha in linhas:
        if (linha.empresa != arvore.empresa or linha.revenda not in arvore.itens or
                identificador(linha.id) in vistos or type(linha.teste) is not bool or
                type(linha.ativa) is not bool):
            raise ValueError("Linha fora da base ou inconsistente")
        vistos.add(linha.id)
        if linha.revenda not in ramo or linha.teste:
            continue
        ativos += int(linha.ativa)
        elegivel = linha.ativa if criterio == "estado" else inteiro(linha.vence_epoch) > agora_epoch
        if elegivel:
            conexoes = inteiro(conexoes + inteiro(linha.conexoes))
    return conexoes, ativos
