"""Agentes fiduciários reescritos para HTTP direto (03/11/2026).

Sem rede: as respostas abaixo reproduzem o formato visto ao vivo nas APIs.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.sources import oliveiratrust, pentagono, vortx
from app.sources.fiduciarios import Cobertura, titulo


def _cob():
    return Cobertura(
        nomes=["Light", "Sabesp"], nome_por_chave={"Light": "Light", "Sabesp": "Sabesp"},
        nome_por_cnpj8={"60444437": "Light"}, nome_por_ticker={"SBSPF3": "Sabesp", "22K1689687": "Light"},
    )


def test_vortx_empresa_por_ticker_cnpj_e_nome():
    cob = _cob()
    deb = {"operation_type_id": "3", "cnpj_emissora": "60.444.437/0001-46", "codIf": "XYZ1", "apelido": "X", "emissor": "Y"}
    cri = {"operation_type_id": "1", "cnpj_emissora": "08.769.451/0001-08", "codIf": "22K1689687", "apelido": "Z", "emissor": "W"}
    cri_cnpj_securitizadora = dict(cri, codIf="OUTRO", cnpj_emissora="60.444.437/0001-46")
    nome = {"operation_type_id": "5", "cnpj_emissora": "", "codIf": "", "apelido": "LIGHT", "emissor": "VIRGO"}
    assert vortx._empresa_da_operacao(deb, cob) == "Light"
    assert vortx._empresa_da_operacao(cri, cob) == "Light"
    # CNPJ só vale para debênture: em CRI/CRA é o da securitizadora.
    assert vortx._empresa_da_operacao(cri_cnpj_securitizadora, cob) is None
    assert vortx._empresa_da_operacao(nome, cob) == "Light"


def test_vortx_datas():
    assert vortx._data("2024-05-23T00:00:00.000Z", so_dia=True).isoformat() == "2024-05-23T15:00:00+00:00"
    assert vortx._data("2024-04-23T10:30:13.673").isoformat() == "2024-04-23T13:30:00+00:00"  # BRT -> UTC


def test_vortx_documentos_filtra_janela(monkeypatch):
    agora = datetime.now(timezone.utc)
    recente = (agora - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S.000")
    antigo = (agora - timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%S.000")
    respostas = {
        "fatos-relevantes": {"relevantFacts": [{"id": 1, "title": "Aviso", "createdDate": recente, "files": [{"url": "https://x/f.pdf"}]}]},
        "documentos-por-tipo/1": [{"type": "Relatório Garantias", "documents": [
            {"url": "https://x/a.pdf", "description": "Garantias.pdf", "uploadTimestamp": recente},
            {"url": "https://x/b.pdf", "description": "Velho.pdf", "uploadTimestamp": antigo}]}],
        "documentos-por-tipo/2": [{"type": "Assembleia Investidores", "documents": [
            {"url": "https://x/c.pdf", "description": "AGD.pdf", "uploadTimestamp": recente}]}],
    }
    monkeypatch.setattr(vortx, "get_json", lambda u, **k: next(v for c, v in respostas.items() if u.endswith(c)))
    arts = vortx._documentos_da_operacao({"codigo": 91018, "codIf": "LIGHD2", "emissao": "22"}, "Light",
                                         agora - timedelta(days=40))
    assert [a.url for a in arts] == ["https://x/f.pdf", "https://x/a.pdf"]
    assert arts[1].title == "Light — Relatório Garantias — Garantias.pdf (22ª emissão)"


def test_oliveiratrust_link_direto():
    assert oliveiratrust._link_direto("https://www.oliveiratrust.com.br/portal/leitor/#https://a/b.pdf") == "https://a/b.pdf"
    assert oliveiratrust._link_direto("https://www.oliveiratrust.com.br/portal/leitor/https://a/b.pdf") == "https://a/b.pdf"
    assert oliveiratrust._link_direto("https://a/c.pdf") == "https://a/c.pdf"


def test_pentagono_pu_categoria_data():
    html = b"""<table><tr><th>Data</th><th>Codigo</th></tr>
    <tr><td>03/11/2026</td><td>SBSPF3</td><td>1</td></tr><tr><td>03/11/2026</td><td>12E0031990</td></tr></table>"""
    assert pentagono._codigos_da_pagina(html) == ["SBSPF3", "12E0031990"]
    assert pentagono._categoria("2026.09.21 - Edital de convocação AGD de 13.10.2026.pdf", "x") == "Edital de convocação"
    assert pentagono._categoria("2026.10.09 - Análise de Quóruns (AGD 09.10.2026).pdf", "x") == "Assembleia"
    assert pentagono._categoria("2026.10.13 - Termo de Não Instalação.pdf", "x") == "Assembleia"
    assert pentagono._categoria("2025.02.03 - 1º Aditamento a Escritura.pdf", "x") == "Aditamento"
    assert pentagono._parse_data_do_nome("2026.10.09 - X.pdf").date().isoformat() == "2026-10-09"
    assert pentagono._parse_data_do_nome("sem data.pdf") is None


def test_titulo():
    assert titulo("Sabesp", "Ata", "AGD.pdf (SBSPF3)") == "Sabesp — Ata — AGD.pdf (SBSPF3)"


ASSINADA = ("https://arquivos-vx-informa.vortx.com.br/6f104b9a-f919-4bb5-b27c-b42959eeac05/"
            "AGD%20-%20LIGHT.pdf?Expires=1793797349&Signature=abc~d&Key-Pair-Id=K2")


def test_vortx_link_estavel():
    est = vortx.link_estavel(91018, ASSINADA)
    assert est == "https://www.vortx.com.br/investidor/dcm/operacao?id=91018#doc-6f104b9a-f919-4bb5-b27c-b42959eeac05"
    assert vortx.eh_link_estavel(est)
    # Mesma URL com outra assinatura (rodada seguinte) dá o mesmo link.
    assert vortx.link_estavel(91018, ASSINADA.replace("abc~d", "xyz")) == est
    assert vortx.link_estavel(91018, "https://x/f.pdf") == "https://x/f.pdf"
    assert not vortx.eh_link_estavel("https://x/f.pdf")


def test_vortx_link_atual(monkeypatch):
    nova = ASSINADA.replace("abc~d", "NOVA")
    def falso(url, **k):
        if url.endswith("documentos-por-tipo/2"):
            return [{"type": "Assembleia", "documents": [{"url": nova}]}]
        return {"data": []}
    monkeypatch.setattr(vortx, "get_json", falso)
    est = vortx.link_estavel(91018, ASSINADA)
    assert vortx.link_atual(est) == nova
    assert vortx.link_atual("https://x/f.pdf") is None
    assert vortx.link_atual(est.replace("6f104b9a", "00000000")) is None


def test_vortx_link_para_tela():
    class A:
        id = 7
        url = vortx.link_estavel(91018, ASSINADA)
    assert vortx.link_para_tela(A) == "/api/documentos/7/abrir"
    A.url = "https://x/f.pdf"
    assert vortx.link_para_tela(A) == "https://x/f.pdf"


def test_cron_auto_jobs_devidos():
    from datetime import datetime
    from app.app import _BRT, _jobs_devidos
    d = lambda h, m, dia=4: datetime(2026, 11, dia, h, m, tzinfo=_BRT)  # 04/11/2026 = quarta
    assert _jobs_devidos(d(8, 47)) == ["news", "assembleias"]
    assert _jobs_devidos(d(8, 50)) == []
    assert _jobs_devidos(d(10, 2)) == ["news", "b3_trades"]
    assert _jobs_devidos(d(10, 17)) == ["news"]
    assert _jobs_devidos(d(10, 7)) == []
    assert _jobs_devidos(d(10, 2, dia=7)) == ["news"]  # sábado: sem B3
    # chamado a cada 5 min, em qualquer offset, cada job sai uma vez por janela
    for off in range(5):
        dia = [j for m in range(off, 60, 5) for j in _jobs_devidos(d(13, m))]
        assert dia.count("news") == 4 and dia.count("b3_trades") == 2 and dia.count("assembleias") == 1


def test_vortx_link_estavel_sem_www_e_relatorio_gerado(monkeypatch):
    est = vortx.link_estavel(91018, ASSINADA).replace("://www.", "://")  # como o banco guarda
    assert vortx.eh_link_estavel(est)
    agora = datetime.now(timezone.utc).isoformat()
    respostas = {
        "fatos-relevantes": {"relevantFacts": []},
        "documentos-por-tipo/1": [{"type": "Relatório de Covenants", "documents": [
            {"url": "https://x/g.pdf", "description": "92920_Jun2024.pdf", "uploadTimestamp": agora, "userId": 0}]}],
        "documentos-por-tipo/2": [{"type": "Covenants", "documents": [
            {"url": "https://x/c.pdf", "description": "Covenant Jun25.pdf", "uploadTimestamp": agora, "userId": 62001}]}],
    }
    monkeypatch.setattr(vortx, "get_json", lambda u, **k: next(v for c, v in respostas.items() if u.endswith(c)))
    arts = vortx._documentos_da_operacao({"codigo": 1, "emissao": "6"}, "X", datetime.now(timezone.utc) - timedelta(days=40))
    assert [a.url for a in arts] == ["https://x/c.pdf"]


def test_nome_de_uma_palavra_so_no_inicio():
    cob = Cobertura(nomes=["Vale", "Light", "BRK Ambiental"],
                    nome_por_chave={"Vale": "Vale", "Light": "Light", "BRK Ambiental": "BRK Ambiental"})
    assert cob.empresa_no_texto("BEVAP", "BIOENERGETICA VALE DO PARACATU S/A") is None
    assert cob.empresa_no_texto("VALE S.A.") == "Vale"
    assert cob.empresa_no_texto("CRI - 1E - LIGHT", "VIRGO") == "Light"
    assert cob.empresa_no_texto("Holding da BRK Ambiental S.A.") == "BRK Ambiental"


def test_vortx_assembleias_pede_o_codigo_if(monkeypatch):
    """A API só devolve a assembleia recente com o codigoIf (CEEE-G, 03/12/2026)."""
    from datetime import datetime, timezone
    from app.sources import vortx

    pedidos = []

    def falso(url, params=None, **kw):
        pedidos.append(params)
        if params.get("codigoIf") != "CGEE13":
            return {"data": []}
        return {"data": [{"data_assembleia": "2026-12-01T00:00:00.000Z", "tipo_documento": "Edital",
                          "titulo": "DEB - CEEE-G 3E 1S", "url": "https://x/edital.pdf"}]}

    monkeypatch.setattr(vortx, "get_json", falso)
    out = vortx._assembleias({"codigo": 94876, "codIf": "CGEE13"}, "CEEE-G", datetime(2026, 11, 1, tzinfo=timezone.utc))
    assert pedidos == [{"operationId": "94876", "codigoIf": "CGEE13"}]
    assert len(out) == 1 and out[0][0] == "https://x/edital.pdf"
    assert "CEEE-G" in out[0][1].title and "Edital" in out[0][1].title
