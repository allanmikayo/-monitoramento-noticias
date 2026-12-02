"""Base de volume só vai para o hub quando há importação nova (02/12/2026)."""
from datetime import date, datetime, timezone

from app.db import Base, SessionLocal, engine
from app.models import AppSetting, MercadoSecundario
from scripts import export_mercado_secundario_dashboard as E


def test_so_exporta_quando_ha_importacao_nova():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        db.query(MercadoSecundario).delete()
        db.query(AppSetting).filter(AppSetting.key == E.MARCA_SETTING).delete()
        db.commit()
        assert E.mudou_desde_ultima(db) is None
        db.add(MercadoSecundario(codigo="AAAA11", data=date(2026, 11, 30), volume=1e6,
                                 importado_em=datetime(2026, 12, 1, 10, tzinfo=timezone.utc)))
        db.commit()
        marca = E.mudou_desde_ultima(db)
        assert marca is not None
        E.gravar_marca(db, marca)
        assert E.mudou_desde_ultima(db) is None
        E.gravar_marca(db, "outra")
        assert E.mudou_desde_ultima(db) == marca
        db.query(MercadoSecundario).delete()
        db.query(AppSetting).filter(AppSetting.key == E.MARCA_SETTING).delete()
        db.commit()


def test_anos_negocios_vai_de_2025_ao_ano_corrente():
    from datetime import date
    from scripts.export_mercado_secundario_dashboard import anos_negocios
    assert anos_negocios(hoje=date(2026, 12, 2)) == [2025, 2026]
    assert anos_negocios(hoje=date(2027, 1, 5)) == [2025, 2026, 2027]
    assert anos_negocios({2024: {}}, hoje=date(2026, 12, 2)) == [2024, 2025, 2026]
