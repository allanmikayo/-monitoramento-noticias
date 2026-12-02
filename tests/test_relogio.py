"""Relógio das coletas frequentes (scripts/relogio.py, 10/11/2026)."""
from datetime import datetime, timedelta

from scripts import relogio as R

TER_11H = datetime(2026, 11, 10, 11, 0, tzinfo=R.BRT)      # terça, pregão
SAB_11H = datetime(2026, 11, 14, 11, 0, tzinfo=R.BRT)      # sábado
TER_20H = datetime(2026, 11, 10, 20, 0, tzinfo=R.BRT)      # terça, depois do pregão


def test_primeira_volta_dispara_os_dois_no_pregao():
    assert R.devidos(TER_11H, {}) == ["scrape.yml", "b3_trades.yml"]


def test_b3_so_no_pregao():
    assert R.devidos(SAB_11H, {}) == ["scrape.yml"]
    assert R.devidos(TER_20H, {}) == ["scrape.yml"]


def test_respeita_o_intervalo_de_cada_um():
    ultimos = {"scrape.yml": TER_11H, "b3_trades.yml": TER_11H}
    assert R.devidos(TER_11H + timedelta(minutes=14), ultimos) == []
    assert R.devidos(TER_11H + timedelta(minutes=15), ultimos) == ["scrape.yml"]
    assert R.devidos(TER_11H + timedelta(minutes=30), ultimos) == ["scrape.yml", "b3_trades.yml"]


def test_horarios_diarios_cobre_o_horario_perdido():
    from datetime import datetime
    from scripts.relogio import BRT, horarios_diarios_devidos
    feitos: set[str] = set()
    assert horarios_diarios_devidos(datetime(2026, 12, 1, 20, 0, tzinfo=BRT), feitos) == []
    assert horarios_diarios_devidos(datetime(2026, 12, 1, 21, 20, tzinfo=BRT), feitos) == ["2026-12-01 21:15"]
    # Relógio que começa de madrugada ainda cobre o horário das 22h45.
    assert horarios_diarios_devidos(datetime(2026, 12, 2, 1, 30, tzinfo=BRT), feitos) == ["2026-12-01 22:45"]
    feitos.add("2026-12-01 22:45")
    assert horarios_diarios_devidos(datetime(2026, 12, 2, 1, 31, tzinfo=BRT), feitos) == []
    assert horarios_diarios_devidos(datetime(2026, 12, 2, 8, 0, tzinfo=BRT), feitos) == ["2026-12-02 07:45"]


def test_cron_auto_aciona_coletas_diarias():
    from datetime import datetime
    from app.app import _BRT, _jobs_devidos
    assert {"spreads_daily", "curva_juros", "securitizados_daily"} <= set(_jobs_devidos(datetime(2026, 12, 1, 21, 16, tzinfo=_BRT)))
    assert "spreads_daily" not in _jobs_devidos(datetime(2026, 12, 1, 21, 21, tzinfo=_BRT))
