"""Consultas da aba "Mercado Primário" (23/09/2026).

O arquivo da CVM responde "quanto, de quem, por quem e quando". Ele não traz
remuneração nem prazo (ver `coleta.py`); desde 26/10/2026 a taxa das
debêntures vem do casamento oferta -> ticker (`casamento.py`) e das
características da emissão (`emissoes.py`). Setor de quem deve vem de
`ofertas_cvm_classificacao` ("Não classificado" quando não casa). Oferta
SECUNDÁRIA fica fora de todo volume: não é dinheiro novo.

DECISÕES QUE VALEM PARA TODOS OS BLOCOS
---------------------------------------
* DUAS DATAS, e a tela escolhe qual usar. REGISTRO é quando a oferta ficou
  apta a sair -- é a data de todas as ofertas, inclusive as que ainda não
  saíram, e é a proxy de "veio a mercado" (a mediana entre registro e
  encerramento é de 4 dias nas debêntures). ENCERRAMENTO é quando a oferta
  de fato se completou, e só existe para quem já encerrou. O fluxo aceita as
  duas; a quebra por investidor é SEMPRE por encerramento, porque é lá que
  a CVM publica quem ficou com o papel.
* Volume é `Valor_Total_Registrado`, o valor da oferta registrada. Não é o
  efetivamente distribuído -- a CVM não publica o colocado nesse arquivo.
* "Incentivada" tem três estados, não dois: S, N e VAZIO (a CVM deixa em
  branco em ~26% das linhas). Em todo lugar que mostra incentivada, o não
  informado aparece separado; somá-lo a "não" seria inventar dado.
* As linhas vêm com poucas colunas de propósito: são ~4.400 ofertas, e
  trazer as 30 colunas de cada uma para agregar em Python custaria alguns MB
  por carga de página sem nenhum ganho.
"""
from __future__ import annotations

import collections
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import OfertaCVM, OfertaCVMClassificacao, OfertaCVMStatus
from .coleta import ROTULO_INSTRUMENTO, STATUS_ABERTO, STATUS_MORTO

JANELAS = ("12m", "24m", "ano", "tudo")
INSTRUMENTOS = tuple(ROTULO_INSTRUMENTO)          # DEB NC NP CRI CRA CDC CR FID CPR
INCENTIVADA = ("", "S", "N")                       # "" = todas
BASES_DATA = ("registro", "encerramento")

# Subscritores. A ordem é a da leitura: primeiro quem encarteirou,
# depois quem comprou de verdade.
GRUPOS = (
    ("qtd_bancos_consorcio", "Bancos do consórcio"),
    ("qtd_outras_if", "Outras instituições financeiras"),
    ("qtd_fundos", "Fundos"),
    ("qtd_pessoa_natural", "Pessoa física"),
    ("qtd_institucionais", "Previdência e seguradoras"),
    ("qtd_estrangeiro", "Estrangeiro"),
    ("qtd_outros", "Outros"),
)
# O que conta como "ficou no balanço de banco" no KPI de encarteiramento.
GRUPOS_BANCO = ("qtd_bancos_consorcio", "qtd_outras_if")

# Uma oferta aberta há muito tempo quase sempre é entulho: registro que não
# virou emissão e vai caducar. A tela marca em vez de esconder -- sumir com
# a linha seria decidir pelo analista.
DIAS_PARADA = 90
TOP_PADRAO = 15


def _coluna_data(base: str):
    return OfertaCVM.data_encerramento if base == "encerramento" else OfertaCVM.data_registro


def _hoje(db: Session) -> date:
    """Data mais recente com registro na base -- não o relógio.

    A CVM publica de madrugada; usar `date.today()` faria a aba parecer
    vazia nas primeiras horas ou num dia sem publicação.
    """
    ultimo = db.scalar(select(func.max(OfertaCVM.data_registro)))
    return ultimo or date.today()


def janela_para_datas(janela: str, hoje: date) -> tuple[date | None, date]:
    if janela == "24m":
        return hoje - timedelta(days=730), hoje
    if janela == "ano":
        return date(hoje.year, 1, 1), hoje
    if janela == "tudo":
        return None, hoje
    return hoje - timedelta(days=365), hoje


_COLUNAS = (
    OfertaCVM.numero_requerimento, OfertaCVM.data_registro, OfertaCVM.data_encerramento,
    OfertaCVM.instrumento, OfertaCVM.valor_total, OfertaCVM.nome_emissor,
    OfertaCVM.lider, OfertaCVM.status, OfertaCVM.incentivado,
    OfertaCVM.regime_distribuicao, OfertaCVM.publico_alvo, OfertaCVM.sustentavel,
    OfertaCVM.bookbuilding, OfertaCVM.n_investidores, OfertaCVM.devedor_curto,
    OfertaCVM.qtd_bancos_consorcio, OfertaCVM.qtd_outras_if, OfertaCVM.qtd_fundos,
    OfertaCVM.qtd_pessoa_natural, OfertaCVM.qtd_institucionais,
    OfertaCVM.qtd_estrangeiro, OfertaCVM.qtd_outros,
)


def _linhas(db: Session, inicio: date | None, fim: date, instrumentos, incentivada: str,
            base: str = "registro"):
    col = _coluna_data(base)
    q = select(*_COLUNAS).where(
        col.is_not(None), col <= fim, OfertaCVM.status.not_in(STATUS_MORTO),
        # Oferta SECUNDÁRIA é um detentor vendendo papel que já existe: não
        # é dinheiro novo para o emissor, então fica fora de todo volume.
        or_(OfertaCVM.tipo_oferta.is_(None), OfertaCVM.tipo_oferta != "SECUNDARIA"),
    )
    if inicio:
        q = q.where(col >= inicio)
    if instrumentos:
        q = q.where(OfertaCVM.instrumento.in_(instrumentos))
    if incentivada in ("S", "N"):
        q = q.where(OfertaCVM.incentivado == incentivada)
    return db.execute(q).all()


def _bi(valor: float) -> float:
    return round((valor or 0) / 1e9, 3)


def _distribuicao(linhas) -> tuple[dict, float]:
    """Volume por grupo de investidor, só nas ofertas JÁ ENCERRADAS.

    A CVM publica a quantidade por tipo de investidor, não o valor. Em vez
    de multiplicar quantidade por preço unitário (que varia por série e
    estoura em oferta com PU atípico), usamos a PARTICIPAÇÃO de cada grupo
    dentro da própria oferta e aplicamos sobre o valor dela. Assim a conta
    não depende da unidade que a CVM usou naquela linha.

    Devolve também o volume coberto -- a tela precisa dizer sobre quanto do
    mercado a leitura vale (na prática, ~99% do volume encerrado).
    """
    por_grupo = {campo: 0.0 for campo, _ in GRUPOS}
    coberto = 0.0
    for r in linhas:
        valor = r.valor_total or 0
        soma = sum(getattr(r, campo) or 0 for campo, _ in GRUPOS)
        if valor <= 0 or soma <= 0 or not r.data_encerramento:
            continue
        coberto += valor
        for campo, _ in GRUPOS:
            por_grupo[campo] += (getattr(r, campo) or 0) / soma * valor
    return por_grupo, coberto


def _serie_mensal(linhas, inicio: date | None, fim: date, base: str = "registro") -> list[dict]:
    """Volume por mês e instrumento, com os meses vazios preenchidos.

    Mês sem nenhuma oferta existe (janeiro é sempre fraco) e precisa aparecer
    como zero: uma barra ausente no meio da série faz o eixo mentir.
    """
    campo = "data_encerramento" if base == "encerramento" else "data_registro"
    por_mes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for r in linhas:
        por_mes[getattr(r, campo).strftime("%Y-%m")][r.instrumento] += (r.valor_total or 0)
    if not inicio:
        datas = [getattr(r, campo) for r in linhas]
        inicio = min(datas) if datas else fim
    meses, cursor = [], date(inicio.year, inicio.month, 1)
    while cursor <= fim:
        chave = cursor.strftime("%Y-%m")
        linha = {"mes": chave + "-01", "total": 0.0}
        for instr in INSTRUMENTOS:
            linha[instr] = _bi(por_mes[chave][instr])
            linha["total"] += linha[instr]
        linha["total"] = round(linha["total"], 3)
        meses.append(linha)
        cursor = date(cursor.year + (cursor.month == 12), (cursor.month % 12) + 1, 1)
    return meses


def _distribuicao_trimestral(linhas) -> list[dict]:
    """Ofertas por subscritor, trimestre a trimestre, em % do volume.

    Responde a pergunta que interessa ao analista de crédito: o banco está
    ficando com o papel ou está conseguindo distribuir? Trimestre e não mês
    porque uma única oferta grande distorce um mês inteiro.
    """
    por_tri: dict[str, list] = collections.defaultdict(list)
    for r in linhas:
        if r.data_encerramento:
            t = f"{r.data_encerramento.year}-T{(r.data_encerramento.month - 1) // 3 + 1}"
            por_tri[t].append(r)
    saida = []
    for t in sorted(por_tri):
        grupos, coberto = _distribuicao(por_tri[t])
        if not coberto:
            continue
        linha = {"trimestre": t, "volume": _bi(coberto)}
        for campo, rotulo in GRUPOS:
            linha[campo] = round(grupos[campo] / coberto * 100, 1)
        linha["encarteirado"] = round(
            sum(grupos[c] for c in GRUPOS_BANCO) / coberto * 100, 1)
        saida.append(linha)
    return saida


def _quem_deve(r) -> str:
    """Quem realmente tomou o dinheiro.

    Em CRI e CRA o emissor é a securitizadora -- somar por emissor colocaria
    Opea e Virgo no topo do ranking de captação, o que não diz nada de
    crédito. Quando a CVM identifica o devedor num formato aproveitável,
    é ele que conta; senão, volta para o emissor.
    """
    return r.devedor_curto or r.nome_emissor


def pipeline(db: Session, instrumentos=(), hoje: date | None = None) -> list[dict]:
    """Ofertas com registro concedido e ainda não encerradas -- o que está
    registrado e ainda pode sair."""
    hoje = hoje or _hoje(db)
    q = select(*_COLUNAS).where(OfertaCVM.status.in_(STATUS_ABERTO))
    if instrumentos:
        q = q.where(OfertaCVM.instrumento.in_(instrumentos))
    linhas = db.execute(q).all()
    saida = []
    for r in linhas:
        dias = (hoje - r.data_registro).days if r.data_registro else None
        saida.append({
            "numero_requerimento": r.numero_requerimento,
            "data_registro": r.data_registro.isoformat() if r.data_registro else None,
            "dias": dias, "parada": bool(dias is not None and dias > DIAS_PARADA),
            "emissor": r.nome_emissor, "devedor": r.devedor_curto,
            "instrumento": r.instrumento,
            "valor": round((r.valor_total or 0) / 1e6, 1), "lider": r.lider or "—",
            "status": r.status, "publico": r.publico_alvo or "—",
        })
    saida.sort(key=lambda x: (x["data_registro"] or ""), reverse=True)
    return saida


def resumo_pipeline(fila: list[dict]) -> dict:
    """Tamanho da fila por instrumento, separando o que ainda está de pé.

    Oferta parada há mais de 90 dias quase sempre é registro que não virou
    emissão: entra no total, mas contada à parte -- somar tudo num número só
    faria a fila parecer maior do que é."""
    vivas = [o for o in fila if not o["parada"]]
    por_instrumento = collections.Counter()
    for o in vivas:
        por_instrumento[o["instrumento"]] += o["valor"]
    return {
        "ofertas": len(fila), "vivas": len(vivas),
        "paradas": len(fila) - len(vivas),
        "volume_vivas": round(sum(o["valor"] for o in vivas) / 1000, 2),   # R$ bi
        "volume_total": round(sum(o["valor"] for o in fila) / 1000, 2),
        "por_instrumento": [{"instrumento": i, "volume": round(v / 1000, 2)}
                            for i, v in por_instrumento.most_common()],
    }


TETO_NOVIDADES = 60


def movimentos(db: Session, dias: int = 30, instrumentos=()) -> list[dict]:
    """O que mudou de status na janela, pela trilha própria.

    Só existe porque guardamos a mudança: o arquivo da CVM é sobrescrito e
    não guarda de onde a oferta veio.
    """
    desde = datetime.now(timezone.utc) - timedelta(days=dias)
    q = (select(OfertaCVMStatus, OfertaCVM)
         .join(OfertaCVM, OfertaCVM.numero_requerimento == OfertaCVMStatus.numero_requerimento)
         .where(OfertaCVMStatus.visto_em >= desde)
         .order_by(OfertaCVMStatus.visto_em.desc())
         .limit(TETO_NOVIDADES))
    if instrumentos:
        q = q.where(OfertaCVM.instrumento.in_(instrumentos))
    saida = []
    for mudanca, oferta in db.execute(q).all():
        saida.append({
            "visto_em": (mudanca.visto_em.replace(tzinfo=timezone.utc)
                         if mudanca.visto_em.tzinfo is None else mudanca.visto_em).isoformat(),
            "emissor": oferta.nome_emissor, "devedor": oferta.devedor_curto,
            "instrumento": oferta.instrumento,
            "valor": round((oferta.valor_total or 0) / 1e6, 1),
            "de": mudanca.status_anterior or "—", "para": mudanca.status_novo,
            "nova": mudanca.status_anterior is None, "lider": oferta.lider or "—",
        })
    return saida


NAO_CLASSIFICADO = "Não classificado"
TOP_EMISSORES = 25
# Tabelas "Ofertas da Semana/do Mês", no formato do relatório semanal do
# Allan (30/11/2026): só oferta primária ACIMA de R$ 75 milhões.
MINIMO_RELATORIO = 75e6
STATUS_BOOKBUILDING = "Aguardando Bookbuilding"


def _janela_anterior(janela: str, inicio: date | None, fim: date) -> tuple[date | None, date | None]:
    """O mesmo intervalo um ano antes (24 meses: dois anos antes)."""
    if inicio is None:
        return None, None
    anos = 2 if janela == "24m" else 1

    def recua(d: date) -> date:
        try:
            return d.replace(year=d.year - anos)
        except ValueError:          # 29/02
            return d.replace(year=d.year - anos, day=28)
    return recua(inicio), recua(fim)


def _classificacao(db: Session) -> dict:
    try:
        return {c.numero_requerimento: c for c in db.scalars(select(OfertaCVMClassificacao))}
    except Exception:   # tabela ainda não criada pelo job de casamento
        db.rollback()
        return {}


def _pct_de(r, grupos) -> float | None:
    soma = sum(getattr(r, c) or 0 for c, _ in GRUPOS)
    if not soma or not r.data_encerramento:
        return None
    return round(sum(getattr(r, c) or 0 for c in grupos) / soma * 100, 1)


def _pct_banco(r) -> float | None:
    """% da oferta com bancos (consórcio + outras instituições financeiras)."""
    return _pct_de(r, GRUPOS_BANCO)


def _pct_consorcio(r) -> float | None:
    """% da oferta com os bancos do consórcio."""
    return _pct_de(r, ("qtd_bancos_consorcio",))


class _Quem:
    """Quem deve: o devedor que o casamento achou, senão o da CVM."""

    def __init__(self, cls: dict):
        self.cls = cls

    def nome(self, r) -> str:
        c = self.cls.get(r.numero_requerimento)
        return (c.devedor if c and c.devedor else None) or _quem_deve(r) or "—"

    def chave(self, r) -> str:
        from .casamento import nome_normalizado
        return nome_normalizado(self.nome(r)) or r.numero_requerimento

    def setor(self, r) -> str:
        c = self.cls.get(r.numero_requerimento)
        return (c.setor if c and c.setor else None) or NAO_CLASSIFICADO

    def grupo(self, r) -> str | None:
        c = self.cls.get(r.numero_requerimento)
        return c.grupo if c and c.grupo and c.grupo != NAO_CLASSIFICADO else None


def _dentro(r, campo: str, inicio: date | None, fim: date | None) -> bool:
    d = getattr(r, campo)
    return d is not None and (inicio is None or d >= inicio) and (fim is None or d <= fim)


def _kpis(linhas, anteriores, quem: _Quem) -> dict:
    total = sum(r.valor_total or 0 for r in linhas)
    total_ant = sum(r.valor_total or 0 for r in anteriores) if anteriores is not None else None
    por_grupo, coberto = _distribuicao(linhas)
    banco = sum(por_grupo[c] for c in GRUPOS_BANCO)
    emissores = {quem.chave(r) for r in linhas}
    return {
        "volume": _bi(total),
        "volume_anterior": _bi(total_ant) if total_ant is not None else None,
        "variacao": (round(total / total_ant - 1, 4) if total_ant else None),
        "ofertas": len(linhas),
        "emissores": len(emissores),
        "encarteirado_pct": round(banco / coberto * 100, 1) if coberto else 0.0,
        "fundos_pf_pct": round((por_grupo["qtd_fundos"] + por_grupo["qtd_pessoa_natural"])
                               / coberto * 100, 1) if coberto else 0.0,
        "pessoa_fisica_pct": round(por_grupo["qtd_pessoa_natural"] / coberto * 100, 1)
        if coberto else 0.0,
        "volume_com_quebra": _bi(coberto),
    }


def _setores(linhas, quem: _Quem) -> list[dict]:
    atual = collections.Counter()
    for r in linhas:
        atual[quem.setor(r)] += r.valor_total or 0
    total = sum(atual.values())
    saida = [{"setor": s, "volume": _bi(v), "share": round(v / total * 100, 1) if total else 0.0}
             for s, v in atual.most_common()]
    # "Não classificado" vai para o fim: é o tamanho do que não sabemos.
    saida.sort(key=lambda x: (x["setor"] == NAO_CLASSIFICADO, -x["volume"]))
    return saida


def _emissores(linhas, quem: _Quem, ordem: str = "volume", top: int = TOP_EMISSORES) -> list[dict]:
    """Maiores emissões da janela (em CRI/CRA, o devedor), por volume ou por
    número de ofertas; empate no outro critério."""
    acc: dict[str, dict] = {}
    for r in linhas:
        k = quem.chave(r)
        e = acc.setdefault(k, {"nome": quem.nome(r), "grupo": quem.grupo(r), "setor": quem.setor(r),
                               "volume": 0.0, "ofertas": 0, "instrumentos": set(),
                               "_cons": 0.0, "_coberto": 0.0})
        v = r.valor_total or 0
        e["volume"] += v
        e["ofertas"] += 1
        e["instrumentos"].add(r.instrumento)
        pc = _pct_consorcio(r)
        if pc is not None and v:
            e["_cons"] += pc * v
            e["_coberto"] += v
        if e["setor"] == NAO_CLASSIFICADO and quem.setor(r) != NAO_CLASSIFICADO:
            e["setor"] = quem.setor(r)
        if not e["grupo"]:
            e["grupo"] = quem.grupo(r)
    if ordem == "ofertas":
        chave = lambda e: (-e["ofertas"], -e["volume"])  # noqa: E731
    else:
        chave = lambda e: (-e["volume"], -e["ofertas"])  # noqa: E731
    return [{
        "nome": e["nome"], "grupo": e["grupo"], "setor": e["setor"],
        "volume": round(e["volume"] / 1e6, 1), "ofertas": e["ofertas"],
        "instrumentos": sorted(e["instrumentos"]),
        "pct_consorcio": round(e["_cons"] / e["_coberto"], 1) if e["_coberto"] else None,
    } for e in sorted(acc.values(), key=chave)[:top]]


def periodo_relatorio(periodo: str, hoje: date) -> tuple[date, date]:
    """Semana: a última semana fechada (segunda a sexta, com a sexta até
    `hoje`). Mês: o último mês fechado (o mês de `hoje` só conta se `hoje`
    for o último dia dele)."""
    if periodo == "semana":
        sexta = hoje - timedelta(days=(hoje.weekday() - 4) % 7)
        return sexta - timedelta(days=4), sexta
    if (hoje + timedelta(days=1)).day == 1:
        ref = hoje
    else:
        ref = date(hoje.year, hoje.month, 1) - timedelta(days=1)
    fim = date(ref.year + (ref.month == 12), ref.month % 12 + 1, 1) - timedelta(days=1)
    return date(ref.year, ref.month, 1), fim


def _aguardando_bookbuilding(r) -> bool:
    """A CVM só dá o registro depois do bookbuilding: oferta viva sem data
    de registro ainda está aguardando."""
    return r.status == STATUS_BOOKBUILDING or (
        r.status in STATUS_ABERTO and not r.data_registro and not r.data_encerramento)


def ofertas_do_periodo(db: Session, hoje: date, instrumentos=(), incentivada: str = "",
                       cls: dict | None = None) -> dict:
    """As duas tabelas do relatório semanal, para a última semana e o último
    mês: ofertas aguardando bookbuilding (pela data do requerimento) e
    ofertas registradas (pela data de registro), primárias, acima de R$ 75
    milhões, mais recentes primeiro."""
    quem = _Quem(cls if cls is not None else _classificacao(db))
    q = select(*_COLUNAS, OfertaCVM.data_requerimento).where(
        OfertaCVM.status.not_in(STATUS_MORTO), OfertaCVM.valor_total > MINIMO_RELATORIO,
        or_(OfertaCVM.tipo_oferta.is_(None), OfertaCVM.tipo_oferta != "SECUNDARIA"),
    )
    if instrumentos:
        q = q.where(OfertaCVM.instrumento.in_(instrumentos))
    if incentivada in ("S", "N"):
        q = q.where(OfertaCVM.incentivado == incentivada)
    linhas = db.execute(q).all()

    def linha(r, d):
        return {"numero_requerimento": r.numero_requerimento, "data": d.isoformat() if d else None,
                "instrumento": r.instrumento, "nome": quem.nome(r),
                "valor": round((r.valor_total or 0) / 1e6)}

    def ordem(o):
        return (o["data"] or "", o["valor"])

    saida = {}
    for periodo in ("semana", "mes"):
        ini, fim = periodo_relatorio(periodo, hoje)
        dentro = lambda d: d is not None and ini <= d <= fim  # noqa: E731
        book = [linha(r, r.data_requerimento) for r in linhas if _aguardando_bookbuilding(r)
                and (r.data_requerimento is None or dentro(r.data_requerimento))]
        reg = [linha(r, r.data_registro) for r in linhas if not _aguardando_bookbuilding(r)
               and dentro(r.data_registro)]
        saida[periodo] = {"inicio": ini.isoformat(), "fim": fim.isoformat(),
                          "bookbuilding": sorted(book, key=ordem, reverse=True),
                          "registradas": sorted(reg, key=ordem, reverse=True)}
    return saida


def painel(db: Session, *, janela: str = "12m", instrumentos=(), incentivada: str = "",
           base: str = "encerramento") -> dict:
    """Tudo que a aba mostra, numa consulta só (reorganizada para crédito em
    26/10/2026; enxugada em 30/11/2026: sem estreantes, ticket, taxa das
    debêntures, "ficaram no balanço" e fila -- entraram as tabelas no
    formato do relatório semanal)."""
    hoje = _hoje(db)
    inicio, fim = janela_para_datas(janela, hoje)
    campo = "data_encerramento" if base == "encerramento" else "data_registro"
    todas = _linhas(db, None, fim, instrumentos, incentivada, base)
    cls = _classificacao(db)
    quem = _Quem(cls)
    linhas = [r for r in todas if _dentro(r, campo, inicio, fim)]
    ini_ant, fim_ant = _janela_anterior(janela, inicio, fim)
    anteriores = [r for r in todas if _dentro(r, campo, ini_ant, fim_ant)] if ini_ant else None
    ultima_coleta = db.scalar(select(func.max(OfertaCVM.atualizado_em)))
    return {
        "janela": janela,
        "base": base,
        "inicio": inicio.isoformat() if inicio else None,
        "inicio_anterior": ini_ant.isoformat() if ini_ant else None,
        "fim_anterior": fim_ant.isoformat() if fim_ant else None,
        "disponivel_ate": hoje.isoformat(),
        "ultima_coleta": ultima_coleta.isoformat() if ultima_coleta else None,
        "classificacao_disponivel": bool(cls),
        "kpis": _kpis(linhas, anteriores, quem),
        "serie": _serie_mensal(linhas, inicio, fim, base),
        "setores": _setores(linhas, quem),
        "emissores": _emissores(linhas, quem, "volume"),
        "emissores_por_ofertas": _emissores(linhas, quem, "ofertas"),
        "distribuicao": _distribuicao_trimestral(linhas),
        "relatorio": ofertas_do_periodo(db, hoje, instrumentos, incentivada, cls),
    }
