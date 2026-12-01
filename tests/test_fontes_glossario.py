"""Aba Fontes e Glossário (01/12/2026)."""
from __future__ import annotations

from datetime import date

from app import fontes_dados
from app.db import Base, SessionLocal, engine


def test_fontes_nao_quebram_com_tabelas_vazias():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        f = fontes_dados.fontes(db, hoje=date(2026, 12, 1))
    assert len(f) == len(fontes_dados.FONTES)
    assert all({"nome", "traz", "quando", "ultimo", "atrasado"} <= set(x) for x in f)


def test_atraso_pela_tolerancia(monkeypatch):
    monkeypatch.setattr(fontes_dados, "FONTES", [
        ("A", "", "", None, lambda db: date(2026, 11, 28), 4),
        ("B", "", "", None, lambda db: date(2026, 11, 20), 4),
        ("C", "", "", None, lambda db: (_ for _ in ()).throw(RuntimeError("sem tabela")), 4),
    ])
    with SessionLocal() as db:
        f = fontes_dados.fontes(db, hoje=date(2026, 12, 1))
    assert [(x["ultimo"], x["atrasado"]) for x in f] == [(date(2026, 11, 28), False), (date(2026, 11, 20), True), (None, True)]


def test_metodologia_e_glossario_preenchidos():
    assert {aba for aba, _ in fontes_dados.METODOLOGIA} >= {"Spreads", "Mercado Primário", "Mercado Secundário"}
    termos = [t for t, _ in fontes_dados.GLOSSARIO]
    assert termos == sorted(termos, key=str.lower)
