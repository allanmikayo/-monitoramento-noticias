"""Dias pendentes da captura diária de CRI/CRA (01/12/2026)."""
from datetime import date

from app.db import Base, SessionLocal, engine
from app.models import SecuritizadoSpread
from scripts import fetch_securitizados as F


def test_pega_so_dias_uteis_que_faltam(monkeypatch):
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.query(SecuritizadoSpread).filter(SecuritizadoSpread.data >= date(2026, 11, 20)).delete()
        db.add(SecuritizadoSpread(codigo="TESTE11", data=date(2026, 11, 27)))
        db.commit()
        try:
            dias = F.dias_pendentes(db, date(2026, 12, 1))
        finally:
            db.query(SecuritizadoSpread).filter(SecuritizadoSpread.codigo == "TESTE11").delete()
            db.commit()
    assert dias == [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26),
                    date(2026, 11, 30), date(2026, 12, 1)]
