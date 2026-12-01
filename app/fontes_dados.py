"""Aba "Fontes e Glossário" (01/12/2026, pedido do Allan, no espírito da
página de glossário do Commodities Datahouse do Itaú BBA).

Três partes: (1) fontes, com o que cada base traz, quando é coletada e o
ÚLTIMO DADO que está no banco (lido na hora: se um robô parar, aparece
aqui); (2) metodologia das contas de cada aba; (3) glossário.

Cada consulta de "último dado" roda isolada: tabela que ainda não existe
(algumas nascem na primeira coleta) vira "—", sem derrubar a página.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models as m

BRT = ZoneInfo("America/Sao_Paulo")


def _artigos(tipo: str):
    return lambda db: db.scalar(select(func.max(func.coalesce(m.Article.published_at, m.Article.found_at)))
                                .where(m.Article.article_type == tipo))


# (nome, o que traz, quando é coletada, link, consulta do último dado,
#  dias corridos de tolerância antes de marcar "atrasado")
FONTES = [
    ("ANBIMA — Debêntures (mercado secundário)",
     "Taxa indicativa, PU, % do PU par, duration e NTN-B de referência de cada debênture precificada; base do spread.",
     "Diária, 21h (dia útil)", "https://www.anbima.com.br/pt_br/informar/taxas-de-debentures.htm",
     lambda db: db.scalar(select(func.max(m.DebentureSpread.data))), 4),
    ("Debentures.com — Estoque e características",
     "Estoque por ativo, CNPJ, incentivada (Lei 12.431), datas e volume de emissão.",
     "Diária, junto com os spreads", "https://www.debentures.com.br",
     lambda db: db.scalar(select(func.max(m.DebentureCaracteristica.atualizado_em))), 4),
    ("ANBIMA — Curvas de juros (ETTJ)",
     "Curvas prefixada, real (IPCA) e inflação implícita por vértice.",
     "Diária, 21h20 (dia útil)", "https://www.anbima.com.br/pt_br/informar/curvas-de-juros-fechamento.htm",
     lambda db: db.scalar(select(func.max(m.CurvaJuros.data))), 4),
    ("ANBIMA — Índices IDA e IMA",
     "Número-índice e variações do IDA-DI, IDA-IPCA Infraestrutura, IMA-S, IRF-M e IMA-B.",
     "Diária, 11h40 e 20h40 (dia útil)", "https://www.anbima.com.br/pt_br/informar/precos-e-indices/indices.htm",
     lambda db: db.scalar(select(func.max(m.IndiceAnbima.data))), 4),
    ("B3 — Negócio a negócio (DEB, CRI e CRA)",
     "Cada negócio do balcão com taxa, quantidade e horário.",
     "A cada 30 min no pregão", "https://arquivos.b3.com.br/bdi/tabelas",
     lambda db: db.scalar(select(func.max(m.NegocioB3.data_negocio))), 4),
    ("Volume negociado (mercado secundário)",
     "Export de volume por ticker e dia, importado em Administração.",
     "Quando o export é importado", None,
     lambda db: db.scalar(select(func.max(m.MercadoSecundario.data))), 10),
    ("CVM — Ofertas públicas (Resolução 160)",
     "Ofertas registradas: instrumento, emissor, volume, datas, status, coordenador e quem subscreveu.",
     "Diária, 07h (seg a sáb)", "https://dados.cvm.gov.br/dataset/oferta-distrib",
     lambda db: db.scalar(select(func.max(m.OfertaCVM.atualizado_em))), 3),
    ("CVM — Entregas de ITR e DFP",
     "Data de entrega das demonstrações financeiras; alimenta o Calendário de Resultados.",
     "Diária, 07h20 (seg a sáb); a CVM atualiza os arquivos semanalmente", "https://dados.cvm.gov.br/dataset/cia_aberta-doc-itr",
     lambda db: db.scalar(select(func.max(m.EntregaResultadoCVM.data_entrega))), 10),
    ("Captação líquida dos fundos de crédito",
     "Exports diário e mensal de captação e PL por segmento (Infra e CP Tradicional), importados em Administração.",
     "Quando o export é importado", None,
     lambda db: db.scalar(select(func.max(m.CaptacaoDiaria.data))), 10),
    ("Notícias (imprensa)",
     "InfoMoney, Money Times, Brazil Journal, Agência Infra, Valor e outras fontes cadastradas.",
     "A cada 15 min", None, _artigos("news"), 2),
    ("Agências de rating (S&P, Moody's Local e Fitch)",
     "Comunicados e ações de rating (título, data e link).",
     "A cada 15 min", None, _artigos("rating_action"), 5),
    ("CVM RAD — Fatos relevantes",
     "Fatos relevantes e documentos das empresas da cobertura.",
     "A cada 15 min", "https://www.rad.cvm.gov.br", _artigos("fato_relevante"), 5),
    ("Agentes fiduciários (Oliveira Trust, Vórtx e Pentágono)",
     "Editais, atas de assembleia, fatos relevantes e relatórios das emissões da cobertura.",
     "3 vezes ao dia (08h47, 13h47, 19h47)", None, _artigos("assembleia"), 7),
    ("Repositório de relatórios (Itaú BBA)",
     "Relatórios de research publicados no Smart.",
     "Quando o Repositório é atualizado", None,
     lambda db: db.scalar(select(func.max(m.Report.published_at))), 30),
]


def _como_data(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return v.astimezone(BRT).date()
    return v


def fontes(db: Session, hoje: date | None = None) -> list[dict]:
    hoje = hoje or datetime.now(BRT).date()
    saida = []
    for nome, traz, quando, link, consulta, tolerancia in FONTES:
        try:
            ultimo = _como_data(consulta(db))
        except Exception:   # tabela ainda não criada
            db.rollback()
            ultimo = None
        atrasado = ultimo is None or (hoje - ultimo) > timedelta(days=tolerancia)
        saida.append({"nome": nome, "traz": traz, "quando": quando, "link": link,
                      "ultimo": ultimo, "atrasado": atrasado})
    return saida


# Metodologia: (aba, [(item, explicação)])
METODOLOGIA = [
    ("Spreads", [
        ("Classes", "IPCA + Incentivadas (IPCA+ e Lei 12.431) e CDI + Tradicionais (CDI+ não incentivada). As duas nunca são "
                    "misturadas; os demais indexadores (% do CDI, prefixado) ficam fora das contas."),
        ("Spread de cada papel", "IPCA+: (1 + taxa indicativa) ÷ (1 + taxa da NTN-B de referência da ANBIMA) − 1, em bps; sem "
                                 "referência, a NTN-B de vértice mais curto do dia. CDI+: a própria sobretaxa × 100."),
        ("Spread médio", "Média ponderada pelo estoque de cada papel: Σ(spread × estoque) ÷ Σ estoque. Só entram papéis "
                         "precificados pela ANBIMA no dia e fora da lista de exclusão manual."),
        ("Bases de comparação", "d-1, WoW, MoM e Personalizado contam posições de boletins publicados (WoW = 5 boletins antes), "
                                "não dias corridos."),
        ("Decomposição do movimento", "A variação do spread médio repartida por grupo econômico, setor ou emissor; inclui o efeito "
                                      "de papéis que entraram ou saíram da base."),
        ("Deságio", "% do PU par abaixo de 100: quanto o papel negocia abaixo do valor de face atualizado."),
    ]),
    ("Mercado Secundário", [
        ("Média diária", "Volume da janela ÷ dias úteis da janela (calendário ANBIMA); dia útil sem negócio conta como zero."),
        ("Giro", "Volume negociado na janela ÷ estoque do papel no fim da janela."),
        ("Classe e emissor", "Vêm do cadastro das debêntures pelo ticker."),
    ]),
    ("Mercado Primário", [
        ("Volume emitido", "Valor total registrado na CVM das ofertas primárias (a oferta secundária fica fora: não é dinheiro "
                           "novo para o emissor). Pela data de encerramento (padrão, mesmo critério da ANBIMA) ou de registro."),
        ("Comparação", "A variação do card compara com o mesmo intervalo do ano anterior (24 meses: dois anos antes)."),
        ("Setor", "Setor de quem deve: debêntures e notas pelo CNPJ do emissor; CRI, CRA, CDCA e CR pelo devedor informado à CVM. "
                  "Sem casamento: \"Não classificado\"."),
        ("Subscritores", "Distribuição de quem subscreveu as ofertas encerradas, pesada pelo volume. Bancos = consórcio + outras "
                         "instituições financeiras."),
        ("Ofertas da Semana / do Mês", "Primárias acima de R$ 75 milhões. Aguardando bookbuilding pela data do requerimento (a CVM só "
                                      "dá o registro depois do book); registradas pela data de registro. Semana = última segunda a "
                                      "sexta fechada; mês = último mês fechado."),
        ("Diferença para a ANBIMA", "Os números da ANBIMA usam também base própria; nas debêntures, a ANBIMA soma operações que não "
                                    "aparecem no arquivo de ofertas da CVM."),
    ]),
    ("Captação Líquida", [
        ("Segmentos", "Infra e CP Tradicional (= CP ex Infra), na classificação atual de cada fundo aplicada a todo o histórico."),
        ("Mês corrente", "Parcial, até a última data do export diário (marcado com *)."),
        ("Gestoras", "Nenhum nome de gestora ou fundo é guardado; só uma chave anônima para contar e medir concentração."),
    ]),
    ("Início", [
        ("Curvas", "ETTJ da ANBIMA no último dado, 5 e 21 dias úteis antes."),
        ("Desempenho dos índices", "Semana = número-índice na data de referência ÷ o da última data até 7 dias corridos antes − 1. "
                                   "12 meses = variação publicada pela ANBIMA. A data de referência é a mais recente em que todos os "
                                   "índices têm valor."),
    ]),
]

GLOSSARIO = [
    ("AGD / AGT", "Assembleia Geral de Debenturistas / de Titulares: onde os credores votam mudanças, waivers e vencimento antecipado."),
    ("Bookbuilding", "Coleta de intenções de investimento que define a taxa final da oferta dentro de uma faixa (taxa teto)."),
    ("bps", "Pontos-base: 1 bps = 0,01 ponto percentual."),
    ("CDCA", "Certificado de Direitos Creditórios do Agronegócio."),
    ("Consórcio", "Instituições contratadas para distribuir a oferta (coordenadores e participantes)."),
    ("CPR-F", "Cédula de Produto Rural Financeira, emitida pelo próprio produtor."),
    ("CR", "Certificado de Recebíveis (Lei 14.430)."),
    ("CRA / CRI", "Certificados de Recebíveis do Agronegócio / Imobiliários, emitidos por securitizadoras com lastro em créditos."),
    ("Debênture incentivada", "Debênture de infraestrutura com isenção de IR para pessoa física (Lei 12.431)."),
    ("Duration", "Prazo médio dos fluxos ponderado pelo valor presente, em anos; mede a sensibilidade do preço à taxa."),
    ("ETTJ", "Estrutura a Termo da Taxa de Juros: a curva de juros por prazo estimada pela ANBIMA."),
    ("FIDC", "Fundo de Investimento em Direitos Creditórios."),
    ("IDA", "Índice de Debêntures ANBIMA: carteira teórica de debêntures (IDA-DI, IDA-IPCA, IDA-IPCA Infraestrutura)."),
    ("IMA", "Índice de Mercado ANBIMA de títulos públicos: IMA-S (Selic), IRF-M (prefixados), IMA-B (IPCA)."),
    ("Nota comercial", "Título de dívida de curto ou médio prazo, sem garantia real em regra, emitido por sociedades em geral."),
    ("NTN-B", "Tesouro IPCA+: título público indexado à inflação, referência do spread dos papéis IPCA+."),
    ("Oferta primária / secundária", "Primária: o emissor capta dinheiro novo. Secundária: quem já tem o papel vende ao mercado."),
    ("PU par", "Valor de face atualizado do papel; % do PU par compara o preço com esse valor."),
    ("Rito automático", "Registro de oferta na CVM sem análise prévia (Resolução 160), usado na maior parte das ofertas a profissionais."),
    ("Spread de crédito", "Prêmio sobre a referência livre de risco (NTN-B ou CDI) que remunera o risco do emissor."),
    ("Taxa indicativa", "Taxa de referência diária divulgada pela ANBIMA a partir de cotações de instituições contribuintes."),
]
