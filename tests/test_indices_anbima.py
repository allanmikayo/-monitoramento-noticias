"""Índices IDA e IMA da ANBIMA na página inicial (30/11/2026). Ver
app/spreads/indices_anbima.py."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.db import Base, SessionLocal, engine
from app.models import IndiceAnbima
from app.spreads import indices_anbima as ia


@pytest.fixture()
def db():
    Base.metadata.create_all(engine)
    s = SessionLocal()
    s.query(IndiceAnbima).delete()
    s.commit()
    yield s
    s.query(IndiceAnbima).delete()
    s.commit()
    s.close()


def test_extrai_lista_crua_e_envelopada():
    cru = [{"indice": "IDA-DI", "data_referencia": "2026-11-26", "numero_indice": "1.234,56",
            "variacao_diaria": 0.05, "variacao_ult12m": "14,10", "peso": 10}]
    linhas = ia.extrair(cru)
    assert linhas[0]["indice"] == "IDA-DI" and linhas[0]["data"] == date(2026, 11, 26)
    assert linhas[0]["numero_indice"] == 1234.56 and linhas[0]["variacao_ult12m"] == 14.10
    env = {"data_referencia": "2026-11-26", "content": [{"indice": "IMA-B", "numero_indice": 10}]}
    assert ia.extrair(env)[0]["data"] == date(2026, 11, 26)
    assert ia.extrair([{"sem": "indice"}]) == []


def test_nome_do_indice_e_comparado_sem_hifen_espaco_ou_caixa():
    assert ia.normalizar("IDA - IPCA Infraestrutura") == "IDAIPCAINFRAESTRUTURA"
    assert ia.normalizar("ima-b") == ia.normalizar("IMA B") == "IMAB"
    assert ia.normalizar("IMA-B 5") != "IMAB"


def test_semana_e_12_meses_na_mesma_data(db):
    nomes = ["IDA-DI", "IDA-IPCA Infraestrutura", "IMA-S", "IRF-M", "IMA-B", "IMA-B 5"]
    dias = [date(2026, 11, 19) + timedelta(days=i) for i in range(8)]
    linhas = []
    for k, d in enumerate(dias):
        for j, n in enumerate(nomes):
            if n.startswith("IDA") and d == dias[-1]:
                continue                      # o IDA sai um dia depois do IMA
            linhas.append({"indice": n, "data": d, "numero_indice": 100 + k * (j + 1),
                           "variacao_diaria": None, "variacao_mensal": None, "variacao_anual": None,
                           "variacao_ult12m": 10.0 + j, "variacao_ult24m": None, "duration": None})
    ia.gravar(db, "IMA", linhas)
    db.commit()
    r = ia.desempenho(db)
    assert r["data_referencia"] == dias[-2].isoformat()
    # 7 dias corridos antes de 25/11 = 18/11, que não existe: vale a última
    # publicada até lá; aqui a série começa em 19/11, então não há base.
    assert r["data_base"] is None
    assert [x["rotulo"] for x in r["indices"]] == [g[0] for g in ia.GRAFICO]
    ida_di = r["indices"][0]
    assert ida_di["semana"] is None and ida_di["ult12m"] == 10.0
    # gravar de novo o mesmo dia substitui, não duplica
    ia.gravar(db, "IMA", linhas[:1])
    db.commit()
    assert db.query(IndiceAnbima).count() == len(linhas)


def test_sem_dado_devolve_vazio(db):
    assert ia.desempenho(db) == {"data_referencia": None, "indices": []}


def test_semana_usa_7_dias_corridos_mesmo_com_feriado(db):
    # 20/11 é feriado: a semana do relatório é 19 a 26/11.
    dias = [date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 21), date(2026, 11, 24),
            date(2026, 11, 25), date(2026, 11, 26)]
    linhas = [{"indice": "IMA-B", "data": d, "numero_indice": 100 + k, "variacao_diaria": None,
               "variacao_mensal": None, "variacao_anual": None, "variacao_ult12m": 11.42,
               "variacao_ult24m": None, "duration": None} for k, d in enumerate(dias)]
    ia.gravar(db, "IMA", linhas)
    db.commit()
    r = ia.desempenho(db)
    assert (r["data_base"], r["data_referencia"]) == ("2026-11-19", "2026-11-26")
    assert r["indices"][0]["semana"] == round((105 / 101 - 1) * 100, 2)
