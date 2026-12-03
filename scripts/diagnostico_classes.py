"""Diagnóstico: de onde vem a classe (IPCA + Incentivadas / CDI + Tradicionais)
de cada ticker do Mercado Secundário, e quanto do volume muda entre a regra do
hub (indexador ANBIMA, senão características) e a regra só pelas
características das debêntures (debentures.com.br).

Entrada: tickers separados por vírgula em DIAG_PARES (só o código; o volume
NÃO passa por aqui, porque as entradas de workflow ficam visíveis no
repositório público). Saída: uma linha por ticker com as duas classes.
"""
from __future__ import annotations

import os

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Debenture, DebentureCaracteristica
from app.spreads.queries import _classe_por_caracteristica


def main() -> None:
    tickers = sorted({t.split(":")[0].strip().upper() for t in os.environ["DIAG_PARES"].split(",") if t.strip()})
    db = SessionLocal()
    debs = {d.codigo: d for d in db.scalars(select(Debenture).where(Debenture.codigo.in_(tickers)))}
    cars = {c.codigo: c for c in db.scalars(
        select(DebentureCaracteristica).where(DebentureCaracteristica.codigo.in_(tickers)))}
    out = ["ticker;hub;caracteristicas;indexador_anbima;incentivada_anbima;indice_emissao;percentual;taxa;incentivada_caract"]
    for t in tickers:
        d, c = debs.get(t), cars.get(t)
        cl_car = _classe_por_caracteristica(c) if c else "sem caracteristica"
        cl_hub = (d.classe or "Outros") if d else (cl_car if c else "sem cadastro")
        out.append(";".join(str(x) if x is not None else "" for x in (
            t, cl_hub, cl_car, d.indexador if d else None, d.incentivada if d else None,
            c.indice_emissao if c else None, c.percentual_emissao if c else None,
            c.taxa_emissao if c else None, c.incentivada if c else None)))
    texto = "```\n" + "\n".join(out) + "\n```"
    print("\n".join(out))
    resumo = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumo:
        with open(resumo, "a", encoding="utf-8") as f:
            f.write(texto + "\n")


if __name__ == "__main__":
    main()
