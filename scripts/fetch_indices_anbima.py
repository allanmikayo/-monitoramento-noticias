"""Captura os resultados diários dos índices IDA e IMA da ANBIMA — ver
app/spreads/indices_anbima.py.

    python -m scripts.fetch_indices_anbima                     # mais recente + dias úteis faltando nas últimas 2 semanas
    python -m scripts.fetch_indices_anbima --start 2026-01-02  # backfill até hoje (ou --end)
    python -m scripts.fetch_indices_anbima --probe             # resposta crua das duas APIs (diagnóstico)

Dia que já está no banco é pulado; dia sem publicação (feriado) volta vazio
da API e é ignorado. Um erro numa família não impede a outra.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal, engine
from app.models import IndiceAnbima
from app.spreads import indices_anbima as ia
from app.spreads.mercado_secundario import dias_uteis

JANELA_PADRAO = 14   # dias corridos olhados para trás na rodada diária (a semana precisa de 7)


def _d(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _probe(dt: date | None) -> int:
    for familia in ia.ENDPOINTS:
        try:
            bruto = ia.buscar(familia, dt)
        except Exception as e:
            print(f"::warning title=indices {familia} probe::{e}")
            continue
        linhas = ia.extrair(bruto)
        nomes = sorted({x["indice"] for x in linhas})
        texto = json.dumps(bruto, ensure_ascii=False)
        resumo = f"linhas={len(linhas)} | indices={nomes} | {texto[:1800]}"
        print(f"::notice title=indices {familia} probe::" + resumo.replace("\n", " "))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--probe", action="store_true")
    a = ap.parse_args()

    if a.probe:
        return _probe(_d(a.start) if a.start else None)

    IndiceAnbima.__table__.create(bind=engine, checkfirst=True)
    fim = _d(a.end) if a.end else date.today()
    inicio = _d(a.start) if a.start else fim - timedelta(days=JANELA_PADRAO)
    falhas = 0
    with SessionLocal() as db:
        for familia in ia.ENDPOINTS:
            gravadas = dias = 0
            try:
                if not a.start:   # rodada diária: a data mais recente primeiro
                    gravadas += ia.gravar(db, familia, ia.extrair(ia.buscar(familia, None)))
                    db.commit()
                existentes = set(db.scalars(select(IndiceAnbima.data).where(IndiceAnbima.familia == familia)))
                for dia in dias_uteis(inicio, fim):
                    if dia in existentes:
                        continue
                    try:
                        n = ia.gravar(db, familia, ia.extrair(ia.buscar(familia, dia)))
                    except Exception as e:  # um dia ruim não derruba o resto
                        print(f"{familia} {dia}: erro {e}")
                        continue
                    if n:
                        gravadas += n
                        dias += 1
                    if dias and dias % 20 == 0:
                        db.commit()
                db.commit()
                ultima = db.scalar(select(IndiceAnbima.data).where(IndiceAnbima.familia == familia)
                                   .order_by(IndiceAnbima.data.desc()).limit(1))
                print(f"::notice title=indices {familia}::{gravadas} linhas gravadas "
                      f"({dias} dias novos no período); mais recente {ultima}")
            except Exception as e:
                db.rollback()
                falhas += 1
                print(f"::error title=indices {familia}::{e}")
        ref = ia.desempenho(db)
        print(f"::notice title=indices grafico::referencia={ref['data_referencia']} base={ref.get('data_base')} "
              + " | ".join(f"{x['rotulo']}: semana {x['semana']} 12m {x['ult12m']}" for x in ref["indices"]))
    return 1 if falhas == len(ia.ENDPOINTS) else 0


if __name__ == "__main__":
    sys.exit(main())
