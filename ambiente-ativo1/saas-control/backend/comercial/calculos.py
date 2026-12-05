"""Regras puras em centavos e centésimos de crédito. Ver Comercial.md."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from calendar import monthrange

MAX = 2**53 - 1  # Inteiro também exato no frontend TypeScript.


def inteiro(valor, minimo=0, maximo=MAX):
    if type(valor) is not int or not minimo <= valor <= maximo:
        raise ValueError("Quantidade ou limite inválido")
    return valor


@dataclass(frozen=True)
class Plano:
    empresa: str
    titular: str
    id: str
    modalidade: str
    centavos: int
    minimo: int = 0
    maximo: int = 0
    ativo: bool = True


@dataclass(frozen=True)
class Previa:
    quantidade: int
    unitario_centavos: int
    adicional_centavos: int
    total_centavos: int


def mensalidade(*, empresa, titular, habilitada, completo, conexoes, modalidade,
                centavos, adicional=0, minimo=0, plano_id=None, plano=None):
    """O servidor deve obter titular, empresa, uso e plano da mesma leitura autorizada."""
    if not empresa or not titular or habilitada is not True or completo is not True:
        raise ValueError("Mensalidade desabilitada ou base incompleta")
    for x in (conexoes, centavos, adicional, minimo):
        inteiro(x)
    teto = 0
    if modalidade == "plan":
        if not (plano and plano.ativo is True and plano.id and
                (plano.empresa, plano.titular, plano.id) == (empresa, titular, plano_id)):
            raise ValueError("Plano indisponível ou fora do escopo")
        modalidade = plano.modalidade
        centavos = inteiro(plano.centavos)
        minimo, teto = inteiro(plano.minimo), inteiro(plano.maximo)
        if teto and teto < minimo:
            raise ValueError("Máximo inferior ao mínimo")
    if modalidade not in ("fixed", "connection"):
        raise ValueError("Modalidade inválida")
    qtd = 1 if modalidade == "fixed" else max(conexoes, minimo)
    if teto:
        qtd = min(qtd, teto)
    return Previa(qtd, centavos, adicional, inteiro(qtd * centavos + adicional))


def recarga(saldo_centesimos, carga_inteira, modo):
    saldo = inteiro(saldo_centesimos)
    meta = inteiro(inteiro(carga_inteira) * 100)
    if modo == "difference":
        return max(saldo, meta)
    if modo == "add":
        return inteiro(saldo + meta)
    raise ValueError("Modalidade de recarga inválida")


def proximo_vencimento(hoje, anterior, dias):
    if type(hoje) is not date or type(anterior) is not date:
        raise ValueError("Forneça as duas datas civis no fuso da empresa")
    return max(hoje, anterior) + timedelta(days=inteiro(dias, 1, 3650))


def primeiro_vencimento(agora_local, dia_fixo, dias):
    if not isinstance(agora_local, datetime) or agora_local.utcoffset() is None:
        raise ValueError("Informe o instante no fuso da empresa")
    inteiro(dia_fixo, 0, 28)
    inteiro(dias, 1, 3650)
    hoje = agora_local.date()
    if not dia_fixo:
        return hoje + timedelta(days=dias)
    if (hoje.day, agora_local.time()) < (dia_fixo, time(23, 30)):
        return hoje.replace(day=dia_fixo)
    return (hoje.replace(day=monthrange(hoje.year, hoje.month)[1]) +
            timedelta(days=1)).replace(day=dia_fixo)


def preco_saas(base_centavos, percentual_ativo):
    # wsUpgradePlanPrice arredonda o líquido, inclusive nos empates positivos.
    return (inteiro(base_centavos, 100) * (100 - inteiro(percentual_ativo, 0, 50)) + 50) // 100


def abatimento_indicacao(total_centavos, saldo_centavos, usar):
    inteiro(total_centavos, 1)
    inteiro(saldo_centavos)
    if type(usar) is not bool:
        raise ValueError("Preferência inválida")
    return min(saldo_centavos, max(0, total_centavos - 100)) if usar else 0


def total_pacote(creditos, unitario_centavos):
    """Somente o subconjunto com preço unitário exato em centavos."""
    return inteiro(inteiro(creditos, 1) * inteiro(unitario_centavos, 1))
