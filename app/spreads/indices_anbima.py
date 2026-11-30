"""Índices da ANBIMA (IDA e IMA) para a página inicial (30/11/2026).

Pedido do Allan: os dois gráficos "Desempenho dos Índices" do relatório
semanal -- a semana (d-5 a d) e os últimos 12 meses -- para IDA-DI,
IDA-IPCA Infraestrutura ("Incentivadas" no relatório), IMA-S, IRF-M e IMA-B.

Fonte: API da ANBIMA (mesmas credenciais dos spreads)
- `/feed/precos-indices/v1/indices/resultados-ida-fechado` (IDA, publicado
  por volta das 11h com o dia útil anterior);
- `/feed/precos-indices/v1/indices/resultados-ima` (IMA, a partir das 20h
  com o próprio dia).
Os dois aceitam `data=AAAA-MM-DD`; sem ela, devolvem a data mais recente.

Contas:
- Semana = número-índice na data de referência ÷ número-índice na última
  data publicada até 7 dias corridos antes − 1 (19 a 26/11, como o
  relatório: o feriado no meio não encurta a semana). A data de
  referência é a mais recente em que TODOS os índices do gráfico têm
  número (o IDA sai um dia depois do IMA; assim o período é um só).
- 12 meses = `variacao_ult12m` publicada pela ANBIMA na data de referência.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import IndiceAnbima

ENDPOINTS = {
    "IDA": "/feed/precos-indices/v1/indices/resultados-ida-fechado",
    "IMA": "/feed/precos-indices/v1/indices/resultados-ima",
}
CAMPOS = ("numero_indice", "variacao_diaria", "variacao_mensal", "variacao_anual",
          "variacao_ult12m", "variacao_ult24m", "duration")

# (rótulo no gráfico, nomes aceitos já normalizados, cor). A ordem é a do
# relatório. O nome que a API manda é comparado sem acento, espaço, hífen e
# caixa: "IDA-DI", "IDA - DI" e "ida di" são o mesmo índice.
GRAFICO = (
    ("IDA - DI", ("IDADI",), "#FF6200"),
    ("IDA - IPCA Incentivadas", ("IDAIPCAINFRAESTRUTURA", "IDAIPCAINFRA"), "#1F3F8A"),
    ("IMA-S (Selic)", ("IMAS",), "#BDBDBD"),
    ("IRF-M (Prefixados)", ("IRFM",), "#6B6B6B"),
    ("IMA-B (IPCA)", ("IMAB",), "#0B0B14"),
)
DIAS_SEMANA = 7


def normalizar(nome: str | None) -> str:
    s = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", s.upper())


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("%", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _data(v) -> date | None:
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date() if v else None
    except ValueError:
        return None


def buscar(familia: str, dt: date | None = None):
    """Resposta crua da API (dt=None: a data mais recente publicada)."""
    from . import anbima_api  # import tardio: o site não precisa de requests/oauth
    import requests

    client_id, _ = anbima_api._client_credentials()
    params = {"data": dt.isoformat()} if dt else {}
    url = f"{anbima_api.BASE_URL}{ENDPOINTS[familia]}"
    headers = {"client_id": client_id, "access_token": anbima_api.get_access_token()}
    resp = requests.get(url, headers=headers, params=params, timeout=60)
    if resp.status_code == 401:
        headers["access_token"] = anbima_api.get_access_token(force_refresh=True)
        resp = requests.get(url, headers=headers, params=params, timeout=60)
    resp.raise_for_status()
    return resp.json()


def extrair(resposta) -> list[dict]:
    """Linhas {indice, data, campos...} de qualquer formato razoável da
    resposta (lista crua, {"content": [...]}, ou aninhado)."""
    saida: list[dict] = []

    def visitar(no, data_pai=None):
        if isinstance(no, list):
            for x in no:
                visitar(x, data_pai)
            return
        if not isinstance(no, dict):
            return
        d = _data(no.get("data_referencia")) or data_pai
        if no.get("indice") and d and any(k in no for k in CAMPOS):
            saida.append({"indice": str(no["indice"]).strip(), "data": d,
                          **{k: _num(no.get(k)) for k in CAMPOS}})
        for v in no.values():
            if isinstance(v, (list, dict)):
                visitar(v, d)

    visitar(resposta)
    return saida


def gravar(db: Session, familia: str, linhas: list[dict]) -> int:
    """Grava/substitui (índice, dia). Devolve quantas linhas entraram."""
    n = 0
    for x in linhas:
        if x["numero_indice"] is None and x["variacao_ult12m"] is None:
            continue
        linha = db.scalar(select(IndiceAnbima).where(
            IndiceAnbima.indice == x["indice"], IndiceAnbima.data == x["data"]))
        if linha is None:
            linha = IndiceAnbima(indice=x["indice"], data=x["data"], familia=familia)
            db.add(linha)
        for k in CAMPOS:
            setattr(linha, k, x[k])
        n += 1
    return n


def desempenho(db: Session) -> dict:
    """Os dois gráficos: semana e 12 meses, na mesma data de referência."""
    try:
        linhas = db.scalars(select(IndiceAnbima).order_by(IndiceAnbima.data.desc())).all()
    except Exception:   # tabela ainda não criada pelo primeiro job
        db.rollback()
        return {"data_referencia": None, "indices": []}
    por_rotulo: dict[str, dict[date, IndiceAnbima]] = {rot: {} for rot, _, _ in GRAFICO}
    for r in linhas:
        n = normalizar(r.indice)
        for rot, nomes, _ in GRAFICO:
            if n in nomes:
                por_rotulo[rot].setdefault(r.data, r)
    presentes = [rot for rot, _, _ in GRAFICO if por_rotulo[rot]]
    if not presentes:
        return {"data_referencia": None, "indices": []}
    # Data em que todos os índices presentes têm número.
    comuns = set.intersection(*(set(por_rotulo[rot]) for rot in presentes))
    if not comuns:
        return {"data_referencia": None, "indices": []}
    datas = sorted(comuns, reverse=True)
    ref = datas[0]
    base = next((d for d in datas if d <= ref - timedelta(days=DIAS_SEMANA)), None)
    saida = []
    for rot, _, cor in GRAFICO:
        if rot not in presentes:
            continue
        atual = por_rotulo[rot][ref]
        anterior = por_rotulo[rot].get(base) if base else None
        semana = None
        if anterior and atual.numero_indice and anterior.numero_indice:
            semana = round((atual.numero_indice / anterior.numero_indice - 1) * 100, 2)
        saida.append({"rotulo": rot, "indice": atual.indice, "cor": cor, "semana": semana,
                      "ult12m": atual.variacao_ult12m})
    return {"data_referencia": ref.isoformat(), "data_base": base.isoformat() if base else None,
            "indices": saida}
