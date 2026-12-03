"""Diagnóstico: de onde vem a classe (IPCA + Incentivadas / CDI + Tradicionais)
de cada ticker do Mercado Secundário, e quanto do volume muda entre a regra do
hub (indexador ANBIMA, senão características) e a regra só pelas
características das debêntures (debentures.com.br).

Entrada: TICKER:VOLUME separados por vírgula (volume somado do período), em
DIAG_PARES; DIAG_DIAS = número de dias para a média. Saída no resumo do Actions.
"""
from __future__ import annotations

import os
from collections import defaultdict

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Debenture, DebentureCaracteristica
from app.spreads.queries import _classe_por_caracteristica


def main() -> None:
    pares = {}
    for item in os.environ["DIAG_PARES"].split(","):
        t, v = item.split(":")
        pares[t.strip().upper()] = float(v)
    dias = int(os.environ.get("DIAG_DIAS", "5"))
    db = SessionLocal()
    debs = {d.codigo: d for d in db.scalars(select(Debenture).where(Debenture.codigo.in_(list(pares))))}
    cars = {c.codigo: c for c in db.scalars(
        select(DebentureCaracteristica).where(DebentureCaracteristica.codigo.in_(list(pares))))}
    hub, car = defaultdict(float), defaultdict(float)
    linhas = []
    for t, v in pares.items():
        d, c = debs.get(t), cars.get(t)
        cl_car = _classe_por_caracteristica(c) if c else "sem característica"
        cl_hub = (d.classe or "Outros") if d else (cl_car if c else "sem cadastro")
        hub[cl_hub] += v
        car[cl_car] += v
        if cl_hub != cl_car or cl_hub not in ("IPCA + Incentivadas", "CDI + Tradicionais"):
            linhas.append((v, t, cl_hub, cl_car,
                           d.indexador if d else "", d.incentivada if d else "",
                           c.indice_emissao if c else "", c.percentual_emissao if c else "",
                           c.taxa_emissao if c else "", c.incentivada if c else ""))
    out = ["## Volume médio por dia (R$ milhões)", "", "| Classe | Regra do hub | Só características |", "|---|---|---|"]
    for k in sorted(set(hub) | set(car)):
        out.append(f"| {k} | {hub[k] / dias / 1e6:.1f} | {car[k] / dias / 1e6:.1f} |")
    out += ["", "## Tickers fora das duas classes ou com classe diferente entre as regras", "",
            "| Ticker | Vol. período (R$ mi) | Hub | Características | Indexador ANBIMA | Incent. ANBIMA | Índice emissão | % | Taxa | Incentivada (caract.) |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for v, *rest in sorted(linhas, reverse=True):
        t, a, b, *x = rest
        out.append(f"| {t} | {v / 1e6:.1f} | {a} | {b} | " + " | ".join(str(i) for i in x) + " |")
    texto = "\n".join(out)
    print(texto)
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write(texto + "\n")


if __name__ == "__main__":
    main()
