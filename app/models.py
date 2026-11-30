"""Models SQLAlchemy — esquema pensado para funcionar igual em SQLite (local)
e Postgres/Supabase (nuvem, futuro). Nomes de tabela em inglês para casar
com o padrão do Supabase (auth.users é separado; aqui usamos 'users' próprio
por enquanto e migramos para supabase auth mais adiante — ver CLAUDE.md)."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    Column,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .spreads.ratings import SEM_RATING


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Cobertura: setores, empresas, keywords extras por setor
# ---------------------------------------------------------------------------

class Sector(Base):
    __tablename__ = "sectors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)

    companies: Mapped[list["Company"]] = relationship(back_populates="sector", cascade="all, delete-orphan")
    extra_keywords: Mapped[list["SectorKeyword"]] = relationship(back_populates="sector", cascade="all, delete-orphan")


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sector_id: Mapped[int] = mapped_column(ForeignKey("sectors.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    analyst: Mapped[str | None] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

    sector: Mapped["Sector"] = relationship(back_populates="companies")
    aliases: Mapped[list["CompanyAlias"]] = relationship(back_populates="company", cascade="all, delete-orphan")

    __table_args__ = (UniqueConstraint("sector_id", "name", name="uq_company_sector_name"),)


class CompanyAlias(Base):
    """Variações de nome/ticker usadas para casar keywords (ex.: 'Vale' -> 'VALE3', 'Vale S.A.')."""
    __tablename__ = "company_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False)
    alias: Mapped[str] = mapped_column(String(200), nullable=False)

    company: Mapped["Company"] = relationship(back_populates="aliases")

    __table_args__ = (UniqueConstraint("company_id", "alias", name="uq_alias_company"),)


class SectorKeyword(Base):
    """Termos genéricos do setor (ex.: 'ANEEL', 'tarifa de energia'), além dos nomes de empresa."""
    __tablename__ = "sector_keywords"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sector_id: Mapped[int] = mapped_column(ForeignKey("sectors.id"), nullable=False)
    keyword: Mapped[str] = mapped_column(String(200), nullable=False)

    sector: Mapped["Sector"] = relationship(back_populates="extra_keywords")

    __table_args__ = (UniqueConstraint("sector_id", "keyword", name="uq_sector_keyword"),)


# ---------------------------------------------------------------------------
# Fontes
# ---------------------------------------------------------------------------

class Source(Base):
    """Um site/portal monitorado. `kind` indica o tipo de coletor usado no pipeline."""
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    domain: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="news")  # news | rating_agency | regulatory
    kind: Mapped[str] = mapped_column(String(50), default="html")      # rss | html | api
    scraper_module: Mapped[str] = mapped_column(String(120))            # ex.: 'infomoney'
    url: Mapped[str] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    requires_login: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(20), default="global")     # all | global | specific
    notes: Mapped[str | None] = mapped_column(Text)


class SourceKeyword(Base):
    """Keywords específicas de uma fonte, usadas quando source.mode == 'specific'."""
    __tablename__ = "source_keywords"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), nullable=False)
    keyword: Mapped[str] = mapped_column(String(200), nullable=False)

    __table_args__ = (UniqueConstraint("source_id", "keyword", name="uq_source_keyword"),)


# ---------------------------------------------------------------------------
# Artigos
# ---------------------------------------------------------------------------

article_company = Table(
    "article_company",
    Base.metadata,
    Column("article_id", Integer, ForeignKey("articles.id"), primary_key=True),
    Column("company_id", Integer, ForeignKey("companies.id"), primary_key=True),
)

# Tag de SETOR (17/07/2026, pedido do Allan): quando uma noticia bate so'
# com um termo de setor (ex.: "saneamento", "Copom") e nao cita nenhuma
# empresa especifica da cobertura, antes isso grudava TODAS as empresas
# daquele setor no artigo (poluia a lista de chips com empresas que a
# noticia nem cita). Agora esse caso vira uma tag de SETOR separada (sem
# empresa nenhuma anexada) -- ver taxonomy.resolve_coverage.
article_sector = Table(
    "article_sector",
    Base.metadata,
    Column("article_id", Integer, ForeignKey("articles.id"), primary_key=True),
    Column("sector_id", Integer, ForeignKey("sectors.id"), primary_key=True),
)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    domain: Mapped[str] = mapped_column(String(200), nullable=False)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    article_type: Mapped[str] = mapped_column(String(30), default="news")  # news | rating_action | fato_relevante
    title: Mapped[str] = mapped_column(Text, nullable=False)
    snippet: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    matched_keywords: Mapped[str] = mapped_column(Text, default="[]")  # json list
    # True se bateu com alguma empresa/palavra-chave da cobertura (setor ou
    # empresa específica). Artigos que não bateram também são guardados
    # (para o usuário poder auditar o que foi capturado mas filtrado) --
    # esse campo é o que diferencia "Minha cobertura" de "Todos" no filtro
    # do dashboard. Ações de rating aparecem em "Minha cobertura" mesmo com
    # is_covered=False (ver store.list_articles).
    is_covered: Mapped[bool] = mapped_column(Boolean, default=True)

    companies: Mapped[list["Company"]] = relationship(secondary=article_company)
    sector_tags: Mapped[list["Sector"]] = relationship(secondary=article_sector)


# ÍNDICE DE TEMPO DA TABELA `articles` (08/09/2026).
#
# `articles` não tinha nenhum índice além da chave primária e da unicidade
# de URL -- e TODA consulta do dashboard filtra por janela de tempo e ordena
# por data. Resultado medido no diagnóstico do Supabase: 1.840 varreduras
# completas da tabela, 8.982.042 linhas lidas sequencialmente.
#
# É um índice sobre EXPRESSÃO, não sobre coluna, porque a data que importa é
# `published_at` quando existe e `found_at` quando não existe -- ver
# `store.DATA_ARTIGO`, que precisa continuar escrevendo a expressão do mesmo
# jeito, senão o Postgres não reconhece que este índice serve.
#
# DESC porque a tela sempre mostra do mais novo pro mais antigo: assim o
# índice entrega o filtro e a ordenação na mesma passada, sem sort.
#
# Declarado depois da classe (mesmo padrão de `ix_reports_published_at`).
# Em banco que já existe ele NÃO nasce sozinho -- rode `python -m
# scripts.init_db`, que é onde mora o DDL desde 13/08/2026.
Index("ix_articles_data", func.coalesce(Article.published_at, Article.found_at).desc())


# ---------------------------------------------------------------------------
# Repositório de Relatórios (Smart) — 13/08/2026, pedido do Allan
#
# Catálogo dos relatórios do time de Fixed Income Credit Research publicados
# no Smart (itau.com.br/itaubba-pt/portal/credit). O Smart tagueia relatório
# por ticker de bolsa, o que não existe em renda fixa: um relatório chamado
# "Resultados 2T26 - Parte 1" analisa 20 empresas e o especialista que busca
# pelo nome da empresa não acha. Aqui a tag é resolvida por nome de empresa,
# reaproveitando Sector/Company/CompanyAlias que já existem para as notícias
# (um cadastro só serve os dois módulos — mexer em Fontes & Empresas melhora
# o casamento aqui e lá).
#
# Mesmo desenho de Article: N:N com Company, mais uma tag de SETOR separada
# para o caso "relatório setorial que não cita empresa específica" (ex.:
# "Update Setorial - Locadoras") — ver comentário de article_sector acima,
# o problema é idêntico.
# ---------------------------------------------------------------------------

report_company = Table(
    "report_company",
    Base.metadata,
    Column("report_id", String(36), ForeignKey("reports.id"), primary_key=True),
    Column("company_id", Integer, ForeignKey("companies.id"), primary_key=True),
    # True quando a empresa aparece no TÍTULO (o relatório é sobre ela);
    # False quando só é citada no resumo. A UI pinta as duas diferente —
    # sem isso, "PRIO: Quick Take" e uma menção de passagem à Usiminas no
    # mesmo relatório ficariam indistinguíveis.
    Column("principal", Boolean, default=False),
)

report_sector = Table(
    "report_sector",
    Base.metadata,
    Column("report_id", String(36), ForeignKey("reports.id"), primary_key=True),
    Column("sector_id", Integer, ForeignKey("sectors.id"), primary_key=True),
)


class Report(Base):
    __tablename__ = "reports"

    # O id é o UUID do próprio Smart — a URL de consulta é
    # https://www.itau.com.br/itaubba-pt/portal/credit/report/{id}. Usar o id
    # da origem como PK torna a ingestão idempotente: o bookmarklet pode
    # reenviar os mesmos relatórios sem duplicar.
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    published_at: Mapped[date | None] = mapped_column(Date)
    category: Mapped[str | None] = mapped_column(String(80))     # Quarterly Results Update | Market Dynamics | Credit Fundamentals
    investment_type: Mapped[str | None] = mapped_column(String(40))  # Offshore | Local | Retail
    analyst: Mapped[str | None] = mapped_column(String(120))
    # Relatório de mercado (Semanal, Top Picks, Market Highlights): nunca é
    # sobre empresa. Fica fora da fila de revisão para ela não encher de
    # falso positivo — são ~40% da base.
    is_market: Mapped[bool] = mapped_column(Boolean, default=False)
    # Alguém ajustou as tags à mão pela interface; a reingestão não
    # sobrescreve o que foi revisado por humano.
    reviewed: Mapped[bool] = mapped_column(Boolean, default=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    companies: Mapped[list["Company"]] = relationship(secondary=report_company)
    sector_tags: Mapped[list["Sector"]] = relationship(secondary=report_sector)


Index("ix_reports_published_at", Report.published_at)


# ---------------------------------------------------------------------------
# Usuários, sessões, confirmação de e-mail
#
# Schema pensado para migrar depois para o Supabase Auth: os campos
# equivalem ao que o Supabase já guarda (id uuid, email, role via tabela
# 'profiles', confirmação de e-mail). Por ora local com hash bcrypt próprio.
# ---------------------------------------------------------------------------

class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="user")  # admin | user
    email_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    tokens: Mapped[list["EmailToken"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    sessions: Mapped[list["Session"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class EmailToken(Base):
    """Token de confirmação de cadastro (ou reset de senha, futuramente)."""
    __tablename__ = "email_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    purpose: Mapped[str] = mapped_column(String(30), default="confirm_email")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped["User"] = relationship(back_populates="tokens")


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default=lambda: uuid.uuid4().hex)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)

    user: Mapped["User"] = relationship(back_populates="sessions")


class LoginCode(Base):
    """Código de 6 dígitos mandado por e-mail para entrar (22/09/2026).

    O TI do Allan pediu para o Hub não guardar senha de ninguém. A pessoa
    digita o e-mail, recebe o código, confirma e entra -- o e-mail vira a
    identidade (e é o que o painel de uso mostra).

    Guardamos só o HASH do código. Com 1 milhão de combinações o hash
    sozinho não segura um ataque de força bruta offline; quem segura é o
    conjunto validade curta (10 min) + máximo de tentativas por código +
    limite de envios por e-mail e por IP (ver `app/login_codigo.py`).
    """
    __tablename__ = "login_codes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(200), nullable=False)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    ip_address: Mapped[str | None] = mapped_column(String(64))

    __table_args__ = (
        Index("ix_login_codes_email_criado", "email", "created_at"),
        Index("ix_login_codes_ip_criado", "ip_address", "created_at"),
    )


class UsoEvento(Base):
    """Um clique/filtro/visita no Hub, para o painel de uso do admin
    (22/09/2026).

    Vocabulário curto e fixo em `acao` (ver `app/uso.py::ACOES`) de
    propósito: é o que permite o painel somar "empresa" vinda do
    Repositório, das Notícias e dos Emissores numa lista só.
    `user_id` vazio = visitante sem login (só o Repositório é público);
    `visitante` é um id aleatório do navegador, só para contar pessoas
    distintas -- não identifica ninguém.
    """
    __tablename__ = "uso_eventos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    user_id: Mapped[str | None] = mapped_column(String(36))
    visitante: Mapped[str | None] = mapped_column(String(40))
    aba: Mapped[str] = mapped_column(String(40), nullable=False)
    acao: Mapped[str] = mapped_column(String(20), nullable=False)
    alvo: Mapped[str] = mapped_column(String(200), default="")

    __table_args__ = (
        Index("ix_uso_eventos_criado", "criado_em"),
        Index("ix_uso_eventos_acao_criado", "acao", "criado_em"),
    )


# ---------------------------------------------------------------------------
# Mercado primário — ofertas públicas (CVM Dados Abertos)
# ---------------------------------------------------------------------------

class OfertaCVM(Base):
    """Uma oferta pública de dívida registrada na CVM (23/09/2026).

    Fonte: `oferta_resolucao_160.csv`, dentro do zip de Ofertas de
    Distribuição do Portal de Dados Abertos. O arquivo é reescrito INTEIRO
    toda madrugada e é uma FOTO, não um extrato: a mesma linha muda de
    status ao longo do tempo (Registro Concedido -> Oferta Encerrada) e o
    estado anterior desaparece da origem. Por isso a chave é o número do
    requerimento (a oferta, não o dia) e toda troca de status vai para
    `OfertaCVMStatus` antes de ser sobrescrita aqui.

    Guardamos só debêntures, CRI e CRA (pedido do Allan) e só os campos que
    a aba usa -- das 71 colunas do arquivo, a maioria é preenchimento de
    formulário de fundo, sem uso para crédito corporativo.
    """
    __tablename__ = "ofertas_cvm"

    numero_requerimento: Mapped[str] = mapped_column(String(40), primary_key=True)
    numero_processo: Mapped[str | None] = mapped_column(String(50))

    data_requerimento: Mapped[date | None] = mapped_column(Date)
    data_registro: Mapped[date | None] = mapped_column(Date)
    data_encerramento: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(40), default="")

    instrumento: Mapped[str] = mapped_column(String(3), default="")   # DEB NC NP CRI CRA CDC CR
    valor_mobiliario: Mapped[str | None] = mapped_column(String(80))  # texto cru da CVM

    cnpj_emissor: Mapped[str | None] = mapped_column(String(20))
    nome_emissor: Mapped[str] = mapped_column(String(250), default="")
    cnpj_lider: Mapped[str | None] = mapped_column(String(20))
    nome_lider: Mapped[str | None] = mapped_column(String(250))
    # Nome do líder já limpo ("Itaú BBA"), para a league table não somar o
    # mesmo banco em três grafias diferentes. Ver primario/coleta.py.
    lider: Mapped[str | None] = mapped_column(String(80))

    valor_total: Mapped[float | None] = mapped_column(Float)
    quantidade: Mapped[float | None] = mapped_column(Float)
    emissao: Mapped[str | None] = mapped_column(String(20))

    tipo_oferta: Mapped[str | None] = mapped_column(String(30))        # PRIMARIA | SECUNDARIA | MISTA
    tipo_requerimento: Mapped[str | None] = mapped_column(String(150))
    publico_alvo: Mapped[str | None] = mapped_column(String(30))
    regime_distribuicao: Mapped[str | None] = mapped_column(String(40))
    bookbuilding: Mapped[str | None] = mapped_column(String(5))
    oferta_inicial: Mapped[str | None] = mapped_column(String(5))
    reabertura: Mapped[str | None] = mapped_column(String(5))
    # S / N / vazio -- a CVM deixa em branco em ~26% das linhas, então
    # "não incentivada" e "não informado" NÃO são a mesma coisa na tela.
    incentivado: Mapped[str | None] = mapped_column(String(5))
    sustentavel: Mapped[str | None] = mapped_column(String(5))

    # QUEM É O DEVEDOR DE VERDADE. Em CRI e CRA o emissor é a
    # securitizadora (Opea, Virgo, True...), que é veículo, não risco. A CVM
    # publica os devedores num campo de texto livre, preenchido em 100% dos
    # securitizados: é ele que diz "este CRI é da Klabin". `devedor_curto` é
    # a tentativa de extrair só o nome, para dar para somar (ver
    # `coleta.resumir_devedor`); quando o texto não permite, fica vazio e a
    # conta cai no emissor.
    devedor: Mapped[str | None] = mapped_column(Text)
    devedor_curto: Mapped[str | None] = mapped_column(String(80))

    destinacao: Mapped[str | None] = mapped_column(Text)
    tipo_lastro: Mapped[str | None] = mapped_column(String(120))
    agente_fiduciario: Mapped[str | None] = mapped_column(String(250))

    # PARA ONDE FOI O PAPEL (23/09/2026). A CVM publica, na oferta
    # encerrada, a QUANTIDADE de títulos que ficou com cada tipo de
    # investidor. É o campo mais útil da base inteira para crédito: é ele
    # que diz se o banco encarteirou ou se distribuiu. Guardamos os grupos
    # já somados (ver `primario/coleta.py::GRUPOS_INVESTIDOR`) porque é
    # nesse nível que se lê o mercado -- 12 colunas cruas responderiam a
    # mesma pergunta com mais ruído. Medido: 99% do volume encerrado vem
    # com essa quebra preenchida.
    qtd_bancos_consorcio: Mapped[float | None] = mapped_column(Float)
    qtd_outras_if: Mapped[float | None] = mapped_column(Float)
    qtd_fundos: Mapped[float | None] = mapped_column(Float)
    qtd_pessoa_natural: Mapped[float | None] = mapped_column(Float)
    qtd_institucionais: Mapped[float | None] = mapped_column(Float)
    qtd_estrangeiro: Mapped[float | None] = mapped_column(Float)
    qtd_outros: Mapped[float | None] = mapped_column(Float)
    n_investidores: Mapped[int | None] = mapped_column(Integer)

    coletado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_ofertas_cvm_registro", "data_registro"),
        Index("ix_ofertas_cvm_instr_registro", "instrumento", "data_registro"),
        Index("ix_ofertas_cvm_status", "status"),
        Index("ix_ofertas_cvm_emissor", "nome_emissor"),
    )


class OfertaCVMStatus(Base):
    """Trilha de mudanças das ofertas (23/09/2026).

    Uma linha por novidade: oferta que apareceu (`status_anterior` vazio) ou
    que trocou de status. É o que permite responder "o que entrou na fila
    esta semana" e "quanto tempo essa oferta levou do registro ao
    encerramento" -- perguntas que o arquivo da CVM, sendo sobrescrito, não
    responde sozinho. Cresce ~1.000 linhas por ano; é barato de propósito.
    """
    __tablename__ = "ofertas_cvm_status"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    numero_requerimento: Mapped[str] = mapped_column(String(40), nullable=False)
    status_anterior: Mapped[str | None] = mapped_column(String(40))
    status_novo: Mapped[str] = mapped_column(String(40), nullable=False)
    visto_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_ofertas_cvm_status_visto", "visto_em"),
        Index("ix_ofertas_cvm_status_req", "numero_requerimento"),
    )


# ---------------------------------------------------------------------------
# Config e log de execuções
# ---------------------------------------------------------------------------

class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class RunLog(Base):
    __tablename__ = "run_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    n_found: Mapped[int] = mapped_column(Integer, default=0)
    triggered_by: Mapped[str] = mapped_column(String(30), default="scheduler")  # scheduler | manual
    errors: Mapped[str] = mapped_column(Text, default="[]")
    # Detalhe por fonte: [{"name","category","found","new","error"}, ...] — usado
    # no painel de diagnóstico para saber exatamente o que cada fonte retornou.
    sources_json: Mapped[str] = mapped_column(Text, default="[]")


# ---------------------------------------------------------------------------
# Spreads de debêntures (mercado secundário Anbima/debentures.com.br) —
# primeiro módulo do "Hub Credit Research" além do monitoramento de notícias
# (pedido do Allan, 23/07/2026). Ver CLAUDE.md para o desenho completo.
#
# Duas tabelas: `Debenture` guarda o cadastro (relativamente estático — nome,
# indexador, CNPJ, se é incentivada) com UMA linha por Código, sempre
# sobrescrita com a versão mais recente vista. `DebentureSpread` é a série
# histórica de verdade: uma linha por Código+Data, nunca sobrescrita (cada
# nova captura faz upsert só do dia que está sendo processado, então rodar o
# script de novo pro mesmo dia atualiza aquele dia sem duplicar nem apagar
# dias anteriores).
# ---------------------------------------------------------------------------

class Debenture(Base):
    """Cadastro por Código — dado 'de hoje', sem histórico próprio (o
    histórico de taxa/spread/PU etc. mora em DebentureSpread)."""
    __tablename__ = "debentures"

    codigo: Mapped[str] = mapped_column(String(40), primary_key=True)
    nome: Mapped[str | None] = mapped_column(String(200))
    # BUG CORRIGIDO (23/07/2026): String(20)/(10) estouraram contra dado real
    # da Anbima já na primeira captura do Allan (StringDataRightTruncation no
    # Postgres/Supabase -- SQLite não teria acusado, ele não impõe VARCHAR(N)
    # de verdade, por isso só apareceu contra o banco de produção). Larguras
    # generosas de propósito -- não vale a pena arriscar de novo por causa de
    # um valor "código"/"CNPJ" fora do padrão típico de 6/14 caracteres.
    indexador: Mapped[str | None] = mapped_column(String(30))  # "CDI +" | "IPCA +"
    incentivada: Mapped[str | None] = mapped_column(String(20))  # valor cru da Anbima (Sim/Não/vazio)
    cnpj: Mapped[str | None] = mapped_column(String(30))
    # Bucket analítico (pedido do Allan, 23/07/2026): "IPCA + Incentivadas" |
    # "CDI + Tradicionais" | "Outros" -- calculado por app/spreads/fetch.py
    # compute_classe(indexador, incentivada) sempre que um dos dois campos é
    # atualizado (ver app/spreads/persist.py). NÃO comparável entre si (bases
    # de referência diferentes), por isso é o filtro principal do dashboard,
    # não o indexador sozinho.
    classe: Mapped[str | None] = mapped_column(String(30))
    # Vencimento da NTN-B que a Anbima usa como referência pra ESTE papel
    # (campo `referencia_ntnb` do boletim de debêntures -- só vem
    # preenchido pra papel IPCA+, nunca pra CDI+). CORRIGIDO (27/07/2026):
    # Allan apontou que `b3_trades.compute_trade_spreads` estava usando
    # sempre a NTN-B de vértice MAIS CURTO pra todo negócio IPCA+ da B3,
    # errado -- deveria usar a referência ESPECÍFICA do papel (a mesma que
    # `fetch.fetch_spreads` já usa pro card Anbima) e só cair no vértice
    # mais curto quando o papel não tiver essa referência própria. Esse
    # campo guarda a referência (atualizada a cada captura diária, igual
    # `indexador`/`classe`) pra `compute_trade_spreads` conseguir consultar
    # sem precisar rebuscar o boletim inteiro da Anbima.
    referencia_ntnb: Mapped[str | None] = mapped_column(String(20))
    # CONDIÇÕES DA EMISSÃO (11/09/2026, pedido do Allan: "na tabela de dívida
    # não quero taxa indicativa, quero a taxa da emissão").
    #
    # Vêm da base de características do debentures.com.br -- a mesma que já
    # traz CNPJ e Lei 12.431 (ver app/spreads/fetch.py::fetch_caracs), e que
    # é a fonte da verdade do universo de debêntures (a ANBIMA só publica o
    # que está sendo precificado).
    #
    # POR QUE TRÊS COLUNAS PRA UMA TAXA, E NÃO UMA STRING PRONTA: no
    # arquivo, a remuneração não é um campo só. "CDI + 3,50%" é
    # `indice`="DI", `Percentual Multiplicador`=100 e
    # `Juros Criterio Novo - Taxa`=3,5; já "116% do CDI" é o mesmo `indice`
    # com multiplicador 116 e taxa vazia. Guardar os três crus deixa a
    # FORMATAÇÃO mudar sem migração (ver `formatar_taxa_emissao` em
    # app/spreads/queries.py) e mantém o dado utilizável num cálculo, não
    # só numa tela.
    #
    # `indice_emissao` é o rótulo CRU da fonte ("DI", "IPCA", "IGP-M",
    # "PRÉ", "SEM-ÍNDICE"...), deliberadamente separado de `indexador`
    # ("CDI +"/"IPCA +", vocabulário da ANBIMA): são fontes distintas e
    # misturar os dois rótulos na mesma coluna apagaria a diferença.
    data_emissao: Mapped[date | None] = mapped_column(Date)
    indice_emissao: Mapped[str | None] = mapped_column(String(30))
    percentual_emissao: Mapped[float | None] = mapped_column(Float)
    taxa_emissao: Mapped[float | None] = mapped_column(Float)
    # TAXONOMIA POR TICKER (09/09/2026, pedido do Allan).
    #
    # Setor, subsetor e grupo econômico vêm da aba "Tickers" do
    # `Taxonomia_Emissores.xlsx` -- 1.581 tickers, contra 1.365 debêntures na
    # base, então a cobertura é praticamente total. Carregado por
    # `scripts/importar_taxonomia.py`.
    #
    # POR QUE AQUI E NÃO EM `issuers`: a planilha classifica por TICKER, não
    # por emissor, e é por ticker que as consultas agregam. Guardar aqui
    # torna o join desnecessário no caminho quente (a tabela de spread por
    # setor é a mais consultada da Visão Geral) e evita reviver a máquina de
    # `issuers`, que está dormente desde 20/08. Um mesmo emissor PODE ter
    # tickers em subsetores diferentes, e assim isso é representável.
    setor: Mapped[str | None] = mapped_column(String(120))
    subsetor: Mapped[str | None] = mapped_column(String(120))
    grupo_economico: Mapped[str | None] = mapped_column(String(200))
    # Ligação com o cadastro de empresas do monitoramento de notícias (pedido
    # do Allan, 24/07/2026 -- aba "Marcação Emissores"): permite mostrar
    # notícias da empresa ao lado do gráfico de spread dela e agregar todos
    # os tickers de dívida de um mesmo emissor. Preenchido por
    # scripts/match_debenture_issuers.py (heurística de nome, não 100%
    # confiável -- Allan revisa/corrige aliases em /fontes se precisar).
    # NÃO é FK de verdade no schema (sem ondelete/constraint) só pra manter
    # o padrão simples de ALTER TABLE ADD COLUMN já usado nas migrações
    # daqui (ver app/db.py run_migrations).
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))
    # NOVO (04/08/2026): emissor canônico -- é por aqui que a debênture
    # herda setor/subsetor/grupo e o rating médio (ver models.Issuer e
    # app/spreads/issuers.py::vincular_debentures).
    #
    # Coexiste com `company_id`, não substitui: aquele aponta pro cadastro
    # editorial de notícias (~96 empresas cobertas), este pro emissor de
    # mercado (~470). Papel de emissor fora da cobertura tem issuer_id sem
    # company_id -- o caminho pra notícia é debentures -> issuers ->
    # companies, e `Issuer.company_id` é quem faz a ponte.
    issuer_id: Mapped[int | None] = mapped_column(ForeignKey("issuers.id"))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    history: Mapped[list["DebentureSpread"]] = relationship(
        back_populates="debenture", cascade="all, delete-orphan"
    )


# Agregação por setor da Visão Geral (09/09/2026): filtra por `classe` e
# agrupa por setor/subsetor. Sem isto é varredura em `debentures` a cada
# carga da aba.
Index("ix_debenture_taxonomia", Debenture.classe, Debenture.setor, Debenture.subsetor)


class DebentureSpread(Base):
    """Snapshot diário de uma debênture (uma linha por Código+Data)."""
    __tablename__ = "debenture_spreads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(ForeignKey("debentures.codigo"), nullable=False)
    data: Mapped[datetime] = mapped_column(Date, nullable=False)  # data de referência (dia útil, sem hora)
    taxa_indicativa: Mapped[float | None] = mapped_column(Float)
    pu: Mapped[float | None] = mapped_column(Float)
    pct_pu_par: Mapped[float | None] = mapped_column(Float)
    spread: Mapped[float | None] = mapped_column(Float)  # em bps, já calculado (ver app/spreads/fetch.py)
    estoque: Mapped[float | None] = mapped_column(Float)  # R$ milhões
    duration: Mapped[float | None] = mapped_column(Float)  # em anos

    debenture: Mapped["Debenture"] = relationship(back_populates="history")

    __table_args__ = (
        UniqueConstraint("codigo", "data", name="uq_debenture_spread_codigo_data"),
        Index("ix_debenture_spread_data", "data"),
        Index("ix_debenture_spread_codigo", "codigo"),
    )


class DebentureCaracteristica(Base):
    """Arquivo de características do debentures.com.br, INTEIRO (22/10/2026,
    pedido do Allan): uma linha por debênture registrada ou já excluída,
    esteja ou não precificada pela Anbima. `Debenture` só conhece quem já
    apareceu no boletim da Anbima; a aba Emissor precisa da dívida toda do
    emissor -- "tudo que vem da característica como Registrado".

    Regravado inteiro a cada rodada de `scripts/fetch_debenture_spreads.py`
    (o arquivo é um retrato do mercado, não um histórico). `estoque` vem da
    página "estoque por ativo" do mesmo site, no último boletim capturado
    (R$ milhões, mesma unidade de `DebentureSpread.estoque`)."""
    __tablename__ = "debenture_caracteristicas"

    codigo: Mapped[str] = mapped_column(String(40), primary_key=True)
    empresa: Mapped[str | None] = mapped_column(String(300))
    cnpj: Mapped[str | None] = mapped_column(String(30), index=True)
    situacao: Mapped[str | None] = mapped_column(String(40))   # "Registrado" | "Excluído"
    incentivada: Mapped[str | None] = mapped_column(String(20))
    data_emissao: Mapped[date | None] = mapped_column(Date)
    data_vencimento: Mapped[date | None] = mapped_column(Date)
    indice_emissao: Mapped[str | None] = mapped_column(String(30))
    percentual_emissao: Mapped[float | None] = mapped_column(Float)
    taxa_emissao: Mapped[float | None] = mapped_column(Float)
    estoque: Mapped[float | None] = mapped_column(Float)
    data_estoque: Mapped[date | None] = mapped_column(Date)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # DADOS DA EMISSÃO (26/10/2026) -- é por eles que uma oferta da CVM
    # (que não traz ticker) é ligada às suas debêntures: CNPJ + número da
    # emissão + data do registro CVM. Ver app/primario/casamento.py.
    # Colunas novas numa tabela existente: criadas por
    # `db.garantir_colunas` no job diário, não pelo boot.
    emissao: Mapped[int | None] = mapped_column(Integer)
    serie: Mapped[str | None] = mapped_column(String(20))
    registro_cvm: Mapped[str | None] = mapped_column(String(60))
    data_registro_cvm: Mapped[date | None] = mapped_column(Date)
    quantidade_emitida: Mapped[float | None] = mapped_column(Float)
    valor_nominal_emissao: Mapped[float | None] = mapped_column(Float)


class OfertaCVMAtivo(Base):
    """Oferta da CVM (debênture) -> debêntures que ela emitiu (26/10/2026).

    O arquivo de ofertas da CVM não traz ticker; a ligação é inferida por
    `app/primario/casamento.py` (CNPJ + número da emissão + data do
    registro + volume) e regravada inteira a cada rodada. `metodo` diz
    quais chaves bateram e `confianca` resume em alta/média/baixa.
    """
    __tablename__ = "ofertas_cvm_ativos"

    numero_requerimento: Mapped[str] = mapped_column(String(40), primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), primary_key=True)
    metodo: Mapped[str | None] = mapped_column(String(60))
    confianca: Mapped[str | None] = mapped_column(String(10))
    pontos: Mapped[int | None] = mapped_column(Integer)


class OfertaCVMClassificacao(Base):
    """Setor/subsetor/grupo de quem carrega o risco de cada oferta
    (26/10/2026). Debênture: pelo CNPJ do emissor. CRI/CRA: pelo devedor
    (CNPJ citado no campo de devedores, ou a série no cadastro de CRI/CRA).
    Sem casamento: "Não classificado". Regravada a cada rodada."""
    __tablename__ = "ofertas_cvm_classificacao"

    numero_requerimento: Mapped[str] = mapped_column(String(40), primary_key=True)
    devedor: Mapped[str | None] = mapped_column(String(300))
    setor: Mapped[str | None] = mapped_column(String(120))
    subsetor: Mapped[str | None] = mapped_column(String(120))
    grupo: Mapped[str | None] = mapped_column(String(200))
    origem: Mapped[str | None] = mapped_column(String(40))


class NegocioB3(Base):
    """Negócio a negócio da B3 (Boletim Diário do Mercado -- pedido do
    Allan, 24/07/2026): cada linha é UMA operação individual (não
    agregada) em debênture/CRI/CRA, capturada a cada 15 min durante o
    pregão (é a cadência que a própria B3 atualiza essa tabela). Fonte tem
    MUITOS outros tipos de instrumento (CFF, CDCA, COE, CPR, LF...) --
    filtramos só DEB/CRI/CRA (`instrument_type`) porque foi o que o Allan
    pediu, ver app/spreads/b3_trades.py.

    Mostrado na aba "Emissores" filtrado pelos tickers do(s) emissor(es)
    selecionados (mesma lista que já alimenta a tabela de tickers) -- por
    isso hoje só aparece coisa pra DEB de verdade (CRI/CRA não têm
    `company_id`/emissor ligado no cadastro ainda)."""
    __tablename__ = "negocios_b3"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Identificador do negócio na B3 (ex.: "#1009622879") -- único por
    # operação, usado pra não duplicar quando a mesma consulta de 15 em 15
    # min reenvia o dia inteiro de novo (não só os negócios novos).
    trade_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    data_negocio: Mapped[datetime] = mapped_column(Date, nullable=False)
    instrument_type: Mapped[str] = mapped_column(String(10), nullable=False)  # DEB | CRI | CRA
    emissor: Mapped[str | None] = mapped_column(String(300))
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)  # ticker normalizado (ver _normalize_codigo)
    isin: Mapped[str | None] = mapped_column(String(20))
    quantidade: Mapped[float | None] = mapped_column(Float)
    preco: Mapped[float | None] = mapped_column(Float)
    volume: Mapped[float | None] = mapped_column(Float)  # R$
    taxa: Mapped[float | None] = mapped_column(Float)
    # Spread em bps calculado a partir de `taxa` (pedido do Allan,
    # 27/07/2026 -- os cards da aba Emissores mostram spread, não taxa
    # crua, igual ao resto do dashboard). Preenchido em
    # app/spreads/b3_trades.py::compute_trade_spreads no momento da
    # gravação (`persist.save_negocios_b3`), NÃO no fetch -- mesma fórmula
    # de app/spreads/fetch.py::fetch_spreads (CDI+ = taxa*100; IPCA+ usa a
    # NTN-B de vértice mais curto do dia do negócio, já que o negócio a
    # negócio da B3 não traz `referencia_ntnb` por papel como a Anbima
    # traz). None pra negócio de indexador fora de IPCA+Incentivadas/
    # CDI+Tradicionais (não dá pra calcular, mesma regra do resto do
    # dashboard) ou pra ticker que a gente ainda não tem cadastrado.
    spread: Mapped[float | None] = mapped_column(Float)
    origem: Mapped[str | None] = mapped_column(String(40))  # "Pre-registro - Voice" | "Registro"
    horario: Mapped[str | None] = mapped_column(String(10))  # "HH:MM"
    data_liquidacao: Mapped[datetime | None] = mapped_column(Date)
    situacao: Mapped[str | None] = mapped_column(String(20))
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_negocio_b3_codigo", "codigo"),
        Index("ix_negocio_b3_data", "data_negocio"),
    )


# ---------------------------------------------------------------------------
# Securitizados (CRA/CRI) — Fase 2 do Hub (04/08/2026)
#
# Espelha o par `debentures` / `debenture_spreads`: cadastro relativamente
# estático de um lado, série diária do outro. Fonte: API oficial da Anbima,
# endpoint /feed/precos-indices/v1/cri-cra/mercado-secundario (mesma
# credencial OAuth2 já usada pras debêntures).
#
# TRÊS DIFERENÇAS RELEVANTES EM RELAÇÃO A DEBÊNTURE
# -------------------------------------------------
# 1. **Não há ESTOQUE.** A Anbima não publica saldo em aberto de CRI/CRA
#    (a de debêntures vem de outra fonte, ver fetch.fetch_estoque). Sem
#    estoque não dá pra fazer média ponderada — todo agregado de
#    securitizado é média SIMPLES, e isso precisa ficar explícito na tela,
#    porque o resto do dashboard é ponderado (ver CLAUDE.md, "card SPREAD
#    MÉDIO não era ponderado por Estoque", bug de 27/07/2026).
#
# 2. **Existe `%CDI` (DI multiplicativo)**, que debênture não tem. A taxa
#    é um percentual do CDI (ex.: 97,2 = 97,2% do CDI), então o spread é
#    `(taxa - 100) * 100` e pode ser NEGATIVO — papel que paga menos que
#    100% do CDI. Somar isso com CDI+ aditivo não faz sentido nenhum.
#
# 3. **O risco é do ORIGINADOR, não do emissor.** `emissor` é a
#    securitizadora (Opea, True, Virgo — só 12 delas pra 218
#    originadores); ela é veículo, não devedora. Toda classificação
#    (setor, grupo, rating) tem que pendurar em `originador_credito`.
#    Confirmado pelo Allan em 04/08/2026.
# ---------------------------------------------------------------------------

class Securitizado(Base):
    """Cadastro de um CRI/CRA — uma linha por código, sobrescrita."""
    __tablename__ = "securitizados"

    codigo: Mapped[str] = mapped_column(String(40), primary_key=True)
    tipo_ativo: Mapped[str | None] = mapped_column(String(10))  # CRI | CRA
    # Securitizadora (veículo). NÃO é quem carrega o risco -- ver nota 3.
    emissor: Mapped[str | None] = mapped_column(String(300))
    # Quem tomou o crédito. É por ele que se classifica setor/grupo/rating.
    originador_credito: Mapped[str | None] = mapped_column(String(600))
    serie: Mapped[str | None] = mapped_column(String(50))
    emissao: Mapped[str | None] = mapped_column(String(50))
    data_vencimento: Mapped[datetime | None] = mapped_column(Date)
    tipo_remuneracao: Mapped[str | None] = mapped_column(String(50))
    # Derivado de `tipo_remuneracao` (ver spreads/securitizados.py):
    # "IPCA+" | "CDI+" | "%CDI" | "OUTRO". É o filtro principal da aba,
    # porque as três primeiras classes NÃO são comparáveis entre si.
    indexador: Mapped[str | None] = mapped_column(String(30))
    referencia_ntnb: Mapped[str | None] = mapped_column(String(20))
    # TAXONOMIA POR TICKER (09/09/2026, pedido do Allan).
    #
    # Setor, subsetor e grupo econômico vêm da aba "Tickers" do
    # `Taxonomia_Emissores.xlsx` -- 1.581 tickers, contra 1.365 debêntures na
    # base, então a cobertura é praticamente total. Carregado por
    # `scripts/importar_taxonomia.py`.
    #
    # POR QUE AQUI E NÃO EM `issuers`: a planilha classifica por TICKER, não
    # por emissor, e é por ticker que as consultas agregam. Guardar aqui
    # torna o join desnecessário no caminho quente (a tabela de spread por
    # setor é a mais consultada da Visão Geral) e evita reviver a máquina de
    # `issuers`, que está dormente desde 20/08. Um mesmo emissor PODE ter
    # tickers em subsetores diferentes, e assim isso é representável.
    setor: Mapped[str | None] = mapped_column(String(120))
    subsetor: Mapped[str | None] = mapped_column(String(120))
    grupo_economico: Mapped[str | None] = mapped_column(String(200))
    # Emissor canônico resolvido a partir do ORIGINADOR (não do emissor).
    issuer_id: Mapped[int | None] = mapped_column(ForeignKey("issuers.id"))

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    history: Mapped[list["SecuritizadoSpread"]] = relationship(
        back_populates="securitizado", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_securitizado_tipo", "tipo_ativo"),
        Index("ix_securitizado_indexador", "indexador"),
        Index("ix_securitizado_issuer", "issuer_id"),
    )


class SecuritizadoSpread(Base):
    """Snapshot diário de um CRI/CRA (uma linha por Código+Data)."""
    __tablename__ = "securitizado_spreads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(ForeignKey("securitizados.codigo"), nullable=False)
    data: Mapped[datetime] = mapped_column(Date, nullable=False)
    taxa_indicativa: Mapped[float | None] = mapped_column(Float)
    taxa_compra: Mapped[float | None] = mapped_column(Float)
    taxa_venda: Mapped[float | None] = mapped_column(Float)
    desvio_padrao: Mapped[float | None] = mapped_column(Float)
    pu: Mapped[float | None] = mapped_column(Float)
    pct_pu_par: Mapped[float | None] = mapped_column(Float)
    pct_vne: Mapped[float | None] = mapped_column(Float)
    # % REUNE -- quanto da taxa indicativa veio de NEGÓCIO REAL registrado
    # no sistema REUNE da Anbima, em vez de modelo/consulta a dealers.
    #
    # É uma métrica de CONFIANÇA NO PREÇO, e o dashboard do Allan não
    # usava. Spread de papel com REUNE alto é preço observado; com REUNE
    # baixo é estimativa. Tratar os dois igual num ranking de "maiores
    # aberturas" põe ruído de marcação no topo da lista.
    pct_reune: Mapped[float | None] = mapped_column(Float)
    # Em ANOS, igual `DebentureSpread.duration`. A API devolve em dias
    # úteis (o snapshot do Allan guardava assim, ex. 58 e 143) -- aqui é
    # convertido dividindo por 252, senão securitizado e debênture não
    # poderiam ir pro mesmo gráfico de spread × duration.
    duration: Mapped[float | None] = mapped_column(Float)
    taxa_ntnb_ref: Mapped[float | None] = mapped_column(Float)
    # Em bps. Fórmula por indexador (ver spreads/securitizados.py) --
    # a mesma de debênture pra IPCA+/CDI+, mais a de %CDI.
    spread: Mapped[float | None] = mapped_column(Float)

    securitizado: Mapped["Securitizado"] = relationship(back_populates="history")

    __table_args__ = (
        UniqueConstraint("codigo", "data", name="uq_securitizado_spread_codigo_data"),
        Index("ix_securitizado_spread_data", "data"),
        Index("ix_securitizado_spread_codigo", "codigo"),
    )


class NegocioB3Diario(Base):
    """Agregado diário do negócio a negócio da B3 — uma linha por
    Código+Data.

    POR QUE ESTA TABELA EXISTE
    --------------------------
    O Allan pediu histórico longo da B3 para as análises (05/08/2026), e a
    conta não fecha guardando negócio a negócio: são ~12.600 operações de
    DEB/CRI/CRA por dia útil, o que dá **~6,3 milhões de linhas em dois
    anos**. Isso não cabe no Supabase gratuito e deixa lenta qualquer
    consulta que varra o período.

    E não precisa: nenhuma análise da tela consome a operação individual.
    "Anbima × B3", liquidez, volume por setor, giro sobre estoque — todas
    querem, por papel e por dia, o volume, a taxa média e quantos negócios
    houve. Isso são ~1.300 papéis × 500 dias = **~650 mil linhas**, dez
    vezes menos.

    A tabela `negocios_b3` (bruta) continua existindo para a janela
    recente, que alimenta a tabela "negócio a negócio" da aba Emissores —
    lá o dado individual é o produto, não um meio.

    TAXA PONDERADA POR VOLUME, não média simples: um negócio de R$ 50 mil
    e outro de R$ 50 milhões não podem pesar igual na taxa do dia. É o
    mesmo princípio do spread ponderado por estoque no resto do projeto
    (ver CLAUDE.md, bug de 27/07/2026).
    """
    __tablename__ = "negocios_b3_diario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    data: Mapped[datetime] = mapped_column(Date, nullable=False)
    instrument_type: Mapped[str | None] = mapped_column(String(10))  # DEB | CRI | CRA

    n_negocios: Mapped[int] = mapped_column(Integer, default=0)
    volume: Mapped[float | None] = mapped_column(Float)      # R$ somados
    quantidade: Mapped[float | None] = mapped_column(Float)

    taxa_media: Mapped[float | None] = mapped_column(Float)    # ponderada por volume
    taxa_min: Mapped[float | None] = mapped_column(Float)
    taxa_max: Mapped[float | None] = mapped_column(Float)
    spread_medio: Mapped[float | None] = mapped_column(Float)  # bps, ponderado
    spread_min: Mapped[float | None] = mapped_column(Float)
    spread_max: Mapped[float | None] = mapped_column(Float)

    preco_medio: Mapped[float | None] = mapped_column(Float)
    # Maior negócio do dia (R$) -- separa "um bloco só" de "fluxo
    # pulverizado", que é o que distingue liquidez de verdade.
    maior_negocio: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("codigo", "data", name="uq_negocio_b3_diario"),
        Index("ix_negocio_diario_data", "data"),
        Index("ix_negocio_diario_codigo_data", "codigo", "data"),
    )


class MercadoSecundario(Base):
    """Volume negociado por papel e por dia -- base da aba "Mercado
    Secundário" (23/10/2026, pedido do Allan; substitui a aba Balcão B3).

    Vem de um EXPORT que o Allan gera e sobe pela Administração (não é
    coletado por robô). Uma linha por ticker+data, com o que o export traz:
    volume do dia (R$), taxa negociada, indicativa Anbima, taxa da NTN-B/DI
    de referência e o spread já calculado pela fonte.

    O que NÃO é usado daqui para classificar o papel: devedor, setor,
    subsetor e indexador do export ficam guardados só como reserva para
    ticker sem cadastro. O pedido foi usar o TICKER como chave -- emissor,
    setor, subsetor, grupo, indexador e Lei 12.431 vêm do cadastro de
    debêntures do Hub (`debentures`, e `debenture_caracteristicas` para quem
    a Anbima não precifica), resolvidos na hora da consulta. Assim uma
    correção de taxonomia vale para todo o histórico sem reimportar nada.
    """
    __tablename__ = "mercado_secundario"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), nullable=False)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    volume: Mapped[float | None] = mapped_column(Float)          # R$
    spread: Mapped[float | None] = mapped_column(Float)          # bps, como veio do export
    taxa: Mapped[float | None] = mapped_column(Float)            # taxa negociada (% a.a.)
    taxa_anbima: Mapped[float | None] = mapped_column(Float)     # indicativa Anbima do dia
    taxa_referencia: Mapped[float | None] = mapped_column(Float) # NTN-B / DI de referência
    duration: Mapped[float | None] = mapped_column(Float)        # anos
    vencimento: Mapped[date | None] = mapped_column(Date)
    # Reserva para ticker fora do cadastro (ver docstring).
    indexador_fonte: Mapped[str | None] = mapped_column(String(30))
    devedor_fonte: Mapped[str | None] = mapped_column(String(300))
    setor_fonte: Mapped[str | None] = mapped_column(String(120))
    subsetor_fonte: Mapped[str | None] = mapped_column(String(120))
    importado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        UniqueConstraint("codigo", "data", name="uq_mercado_secundario"),
        Index("ix_mercado_secundario_data", "data"),
    )


class CaptacaoDiaria(Base):
    """Captação líquida diária dos fundos de crédito privado (29/10/2026),
    por segmento (Infra / CP ex Infra) e gestora. Vem do export que o Allan
    sobe na Administração (ver app/captacao.py).

    A GESTORA NÃO É GUARDADA PELO NOME: só um hash dela (`gestora`). A aba
    é de sell side e não cita gestora nem fundo; o hash serve só para
    contar quantas gestoras captaram ou resgataram e quanto do fluxo vem
    das maiores, sem dar nome a ninguém."""
    __tablename__ = "captacao_diaria"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[date] = mapped_column(Date, nullable=False)
    segmento: Mapped[str] = mapped_column(String(20), nullable=False)   # "Infra" | "CP ex Infra"
    gestora: Mapped[str] = mapped_column(String(16), nullable=False)    # hash, nunca o nome
    qtd_fundos: Mapped[int | None] = mapped_column(Integer)
    pl: Mapped[float | None] = mapped_column(Float)                      # R$
    captacao: Mapped[float | None] = mapped_column(Float)                # R$, líquida do dia

    __table_args__ = (
        UniqueConstraint("data", "segmento", "gestora", name="uq_captacao_diaria"),
        Index("ix_captacao_diaria_data", "data"),
    )


class CaptacaoMensal(Base):
    """Mesma base, fechada por mês (`captacao` = acumulado do mês; no mês
    corrente, até a última data do export). Gestora só como hash."""
    __tablename__ = "captacao_mensal"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mes: Mapped[date] = mapped_column(Date, nullable=False)              # dia 1 do mês
    segmento: Mapped[str] = mapped_column(String(20), nullable=False)
    gestora: Mapped[str] = mapped_column(String(16), nullable=False)
    qtd_fundos: Mapped[int | None] = mapped_column(Integer)
    pl: Mapped[float | None] = mapped_column(Float)
    captacao: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("mes", "segmento", "gestora", name="uq_captacao_mensal"),
        Index("ix_captacao_mensal_mes", "mes"),
    )


class CurvaJuros(Base):
    """ETTJ da ANBIMA por dia: real (IPCA), prefixada e inflação implícita
    por vértice (26/10/2026, página inicial). `vertices` é JSON
    `[[du, pre, ipca, implicita], ...]` -- ver app/spreads/curva_juros.py."""
    __tablename__ = "curva_juros"

    data: Mapped[date] = mapped_column(Date, primary_key=True)
    vertices: Mapped[str | None] = mapped_column(Text)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class IndiceAnbima(Base):
    """Resultado diário dos índices da ANBIMA (famílias IDA e IMA), uma linha
    por índice e dia (30/11/2026, página inicial: "Desempenho dos Índices").
    Vem da API (`/indices/resultados-ida-fechado` e `/indices/resultados-ima`)
    -- ver app/spreads/indices_anbima.py. Variações em %, como a API manda."""
    __tablename__ = "indices_anbima"
    __table_args__ = (UniqueConstraint("indice", "data", name="uq_indices_anbima_indice_data"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[date] = mapped_column(Date, index=True)
    familia: Mapped[str] = mapped_column(String(4))            # IDA | IMA
    indice: Mapped[str] = mapped_column(String(80))
    numero_indice: Mapped[float | None] = mapped_column(Float)
    variacao_diaria: Mapped[float | None] = mapped_column(Float)
    variacao_mensal: Mapped[float | None] = mapped_column(Float)
    variacao_anual: Mapped[float | None] = mapped_column(Float)
    variacao_ult12m: Mapped[float | None] = mapped_column(Float)
    variacao_ult24m: Mapped[float | None] = mapped_column(Float)
    duration: Mapped[float | None] = mapped_column(Float)


class NtnbReferencia(Base):
    """Cache da curva de NTN-B (taxa por vencimento) do dia -- pedido do
    Allan (27/07/2026): "a taxa de referência não vai mudar ao longo do
    dia", então não faz sentido bater na API da Anbima de novo a cada
    captura de negócio a negócio da B3 (a cada 15 min). Preenchida uma
    vez por dia pelo job diário de spreads (`fetch.fetch_ntnb_curve`,
    chamado de `scripts/fetch_debenture_spreads.py`) e lida por
    `b3_trades.compute_trade_spreads` o resto do dia -- só busca ao vivo
    na Anbima se ainda não tiver cache pra aquele dia (ex.: antes do job
    diário rodar, ver `b3_trades._get_ntnb_curve`).

    AMPLIADO (27/07/2026, mesmo dia): guardava só a taxa de vértice MAIS
    CURTO (`min_ntnb`/`min_venc`) -- Allan apontou que isso é usado errado
    como referência única pra TODO negócio IPCA+ da B3, quando na verdade
    cada papel tem sua PRÓPRIA referência de NTN-B vinda da Anbima
    (`Debenture.referencia_ntnb`). `curva_json` guarda a curva inteira
    (`{vencimento: taxa}`) pra `compute_trade_spreads` poder achar a taxa
    do vencimento específico do papel; `min_ntnb`/`min_venc` continuam
    existindo só como FALLBACK pra papel sem referência própria (mesma
    regra que `fetch.fetch_spreads` já usa pro card Anbima)."""
    __tablename__ = "ntnb_referencia"

    data: Mapped[datetime] = mapped_column(Date, primary_key=True)
    min_ntnb: Mapped[float | None] = mapped_column(Float)
    min_venc: Mapped[str | None] = mapped_column(String(20))
    # JSON de {vencimento: taxa} -- ver docstring acima. Nullable pra não
    # quebrar linhas gravadas antes dessa coluna existir (cache antigo só
    # tinha min_ntnb/min_venc); `b3_trades._get_ntnb_curve` trata
    # curva_json vazio como cache "parcial" e rebusca ao vivo.
    curva_json: Mapped[str | None] = mapped_column(Text)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# ---------------------------------------------------------------------------
# Emissor: taxonomia (setor/subsetor/grupo) e ratings
#
# Fase 1 do Hub Credit Research (04/08/2026) -- fecha as duas lacunas que o
# CLAUDE.md registrava como impeditivas ("spread médio por RATING" e
# "abertura de spread por SETOR", ver seção "O que o relatório semanal do
# Allan tem que este dashboard NÃO cobre").
#
# POR QUE UMA TABELA DE EMISSOR, E NÃO COLUNAS EM `debentures`
# -----------------------------------------------------------
# Validado contra as 93.764 linhas do Dashboard_Snapshot: a taxonomia é
# **100% consistente por emissor** -- nenhum dos 1.517 tickers muda de
# setor/subsetor/grupo ao longo das 84 datas, e nenhum dos 467 emissores
# tem dois setores diferentes. Rating idem: as agências avaliam o emissor,
# não a emissão (as 33 linhas de AEGEA no snapshot são a MESMA ação de
# rating repetida por ticker).
#
# Então o dado natural é por emissor e o ticker herda. Guardar em
# `debentures` significaria repetir a mesma informação ~3,3x (1.517
# tickers / 467 emissores) e abrir espaço pra duas debêntures do mesmo
# emissor divergirem -- estado que a realidade não tem.
#
# `Company` (do monitoramento de notícias) NÃO serve como esta tabela: são
# só as ~96 empresas da cobertura editorial, contra ~470 emissores com
# papel no mercado. `Issuer.company_id` liga as duas quando existe
# cobertura, e é o que permite mostrar notícia ao lado do spread.
# ---------------------------------------------------------------------------

class Issuer(Base):
    """Emissor de dívida — chave da taxonomia e dos ratings.

    A identidade vem de `key` (ver app/spreads/issuer_key.py), não do nome
    cru: a mesma Anbima devolve "AEGEA ... PARTICIPAÇÕES S/A" pela API
    oficial e "AEGEA ... PARTICIPACOES S.A." pela planilha, e casar por
    igualdade literal perdia 45% dos emissores.
    """
    __tablename__ = "issuers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Chave canônica (maiúsculas, sem acento/pontuação/forma societária).
    key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    # Nome "bonito" pra exibir -- o mais recente visto na API da Anbima.
    nome: Mapped[str] = mapped_column(String(300), nullable=False)
    nome_anbima: Mapped[str | None] = mapped_column(String(300))
    cnpj: Mapped[str | None] = mapped_column(String(30))

    setor: Mapped[str | None] = mapped_column(String(120))
    sub_setor: Mapped[str | None] = mapped_column(String(120))
    grupo_economico: Mapped[str | None] = mapped_column(String(200))
    # 'SNAPSHOT' (carga inicial) | 'MANUAL' (editado na Administração) |
    # 'ANBIMA' (emissor novo criado pelo job diário, ainda sem taxonomia).
    taxonomia_origem: Mapped[str | None] = mapped_column(String(20))

    # Liga ao cadastro de empresas do monitoramento de notícias quando a
    # empresa está na cobertura editorial. Nullable: a maioria dos
    # emissores não é coberta. NÃO é FK com constraint, pra manter o
    # padrão de migração simples do projeto (ver db.py run_migrations).
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id"))

    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    ratings: Mapped[list["IssuerRating"]] = relationship(
        back_populates="issuer", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("ix_issuer_setor", "setor"),
        Index("ix_issuer_grupo", "grupo_economico"),
    )


class IssuerAlias(Base):
    """Casamento manual de um nome que a normalização automática não pega.

    Existe porque `issuer_key` é de propósito conservador: normaliza
    grafia, nunca faz fuzzy matching. "AES CAJUINA AB1 HOLDINGS" (API) e
    "CAJUINA AB1 HOLDINGS" (planilha) são o mesmo emissor, mas juntar isso
    por heurística de prefixo juntaria também "ÁGUAS DO RIO 1" com "ÁGUAS
    DO RIO 4" -- e atribuir o rating errado a uma emissão inteira é pior
    do que não atribuir nada.

    Então o que não casa sozinho aparece na Administração e o Allan liga
    na mão, UMA vez por emissor; a ligação fica aqui.
    """
    __tablename__ = "issuer_aliases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issuer_id: Mapped[int] = mapped_column(ForeignKey("issuers.id", ondelete="CASCADE"), nullable=False)
    # Chave normalizada do nome alternativo (não o nome cru -- assim o
    # alias também absorve variação de acento/pontuação do lado dele).
    alias_key: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    alias_nome: Mapped[str | None] = mapped_column(String(300))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class IssuerRating(Base):
    """Uma ação de rating: agência × emissor × data.

    Série histórica, nunca sobrescrita -- é o que permite "quando a
    Fitch rebaixou este emissor?" e o gráfico de spread antes/depois da
    ação. O rating VIGENTE é derivado daqui (ver `IssuerRatingAtual`).
    """
    __tablename__ = "issuer_ratings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issuer_id: Mapped[int] = mapped_column(ForeignKey("issuers.id", ondelete="CASCADE"), nullable=False)
    # NULL = rating do EMISSOR (vale pra todos os papéis dele).
    # Preenchido = rating daquela EMISSÃO específica, que sobrepõe o do
    # emissor só pra ela.
    #
    # DESCOBERTO NA VALIDAÇÃO (04/08/2026): rating não é sempre por
    # emissor. Na base do Allan, a COSAN tem TRÊS níveis simultâneos e
    # estáveis ao longo das 84 datas -- CSAN13/14/16 sempre AAA(bra),
    # CSAN15/18/23/24/33 sempre A+(bra), CSANB2 sempre A(bra). Não é
    # ruído: é tranche com garantia diferente, coisa normal em crédito.
    # A COGNA idem (COGNA3 AAA, o resto AA+).
    #
    # Modelar só por emissor forçaria um rating único e MUDARIA as curvas
    # que ele já analisa -- exatamente o que ele pediu pra não acontecer.
    # 21 emissores precisam disso; os outros ~450 usam `codigo IS NULL`.
    codigo: Mapped[str | None] = mapped_column(String(40))
    agencia: Mapped[str] = mapped_column(String(10), nullable=False)  # FITCH | SP | MOODYS
    # Rating na grafia ORIGINAL da agência ("AA+(bra)", "brAA+", "AA+.br").
    # Guardado cru de propósito: é o que `app/spreads/ratings.py` espera
    # como entrada, e normalizar na gravação perderia a rastreabilidade
    # contra o site da agência.
    rating: Mapped[str | None] = mapped_column(String(30))
    rating_anterior: Mapped[str | None] = mapped_column(String(30))
    perspectiva: Mapped[str | None] = mapped_column(String(40))
    perspectiva_anterior: Mapped[str | None] = mapped_column(String(40))
    acao: Mapped[str | None] = mapped_column(String(40))  # Upgrade | Downgrade | Afirmação | ...
    data_acao: Mapped[datetime] = mapped_column(Date, nullable=False)
    link: Mapped[str | None] = mapped_column(Text)
    origem: Mapped[str | None] = mapped_column(String(30))  # SNAPSHOT | SCRAPING_FITCH | MANUAL | ...
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    issuer: Mapped["Issuer"] = relationship(back_populates="ratings")

    __table_args__ = (
        # Mesma ação capturada de novo (o scraper reprocessa o histórico)
        # não pode duplicar. Inclui `rating` porque duas agências podem
        # publicar no mesmo dia e o mesmo emissor pode ter revisão de
        # escala global e nacional na mesma data.
        UniqueConstraint("issuer_id", "codigo", "agencia", "data_acao", "rating",
                         name="uq_issuer_rating_acao"),
        Index("ix_issuer_rating_issuer", "issuer_id"),
        Index("ix_issuer_rating_codigo", "codigo"),
        Index("ix_issuer_rating_data", "data_acao"),
    )


class IssuerRatingAtual(Base):
    """Rating vigente por emissor + o RATING MÉDIO calculado.

    Tabela derivada, recalculada por inteiro a cada carga de ratings
    (`app/spreads/ratings_sync.py`). Existe pra não obrigar toda query de
    dashboard a fazer um `MAX(data_acao)` correlacionado por agência --
    seriam três subconsultas por emissor em cima de uma tabela que só
    cresce, no caminho quente de todas as telas.

    `notch_medio` (1=AAA .. 22=D) é o que permite ORDENAR por risco.
    Ordenar pela string daria ordem alfabética (A < AA < AAA), que é
    errada -- e é um bug silencioso num eixo de gráfico.
    """
    __tablename__ = "issuer_rating_atual"

    issuer_id: Mapped[int] = mapped_column(
        ForeignKey("issuers.id", ondelete="CASCADE"), primary_key=True
    )
    fitch: Mapped[str | None] = mapped_column(String(30))
    sp: Mapped[str | None] = mapped_column(String(30))
    moodys: Mapped[str | None] = mapped_column(String(30))
    fitch_data: Mapped[datetime | None] = mapped_column(Date)
    sp_data: Mapped[datetime | None] = mapped_column(Date)
    moodys_data: Mapped[datetime | None] = mapped_column(Date)
    # Escala padrão sem sufixo de agência ("AA-"), ou "N.A.".
    #
    # NUNCA NULO. Regra do Allan (04/08/2026): "para o rating médio
    # necessariamente deve ter ou o rating médio ou N.A., nunca em
    # branco". Nulo e "N.A." significam a mesma coisa pro analista, mas
    # se comportam de forma completamente diferente em SQL -- NULL some
    # de `GROUP BY`, quebra comparação (`= 'N.A.'` é falso) e vira buraco
    # silencioso em gráfico. "N.A." é um balde de verdade, com estoque e
    # spread próprios, e precisa aparecer como tal.
    rating_medio: Mapped[str] = mapped_column(
        String(10), nullable=False, default=SEM_RATING, server_default=SEM_RATING
    )
    # `notch_medio` PODE ser nulo -- é o ordenador numérico, e "N.A." não
    # tem posição na escala de risco. Ordenar com NULLS LAST joga o balde
    # sem rating pro fim, que é onde ele deve ficar.
    notch_medio: Mapped[int | None] = mapped_column(Integer)
    n_agencias: Mapped[int] = mapped_column(Integer, default=0)
    # JSON com os valores que não casaram em nenhuma tabela de peso (ex.:
    # {"sp": "brCCC"}). Alimenta a tela de Administração -- ver
    # ratings.ratings_desconhecidos(). Allan decidiu (04/08/2026) NÃO
    # adicionar essas grafias às tabelas de peso, então elas ficam
    # visíveis aqui em vez de sumirem no cálculo.
    desconhecidos_json: Mapped[str | None] = mapped_column(Text)
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        Index("ix_rating_atual_notch", "notch_medio"),
    )


class IssuerRatingPeriodo(Base):
    """Rating médio VIGENTE em cada intervalo de datas (slowly changing
    dimension).

    POR QUE ISTO EXISTE — viés retrospectivo
    ----------------------------------------
    `IssuerRatingAtual` responde "qual o rating hoje?". Não serve pro
    gráfico histórico: juntar o spread de 2025 com o rating de hoje
    atribui a nota atual ao passado inteiro. Um emissor rebaixado no mês
    passado apareceria no balde AAA por dois anos de histórico e depois
    "pularia" de balde — o gráfico de "spread médio AAA no tempo"
    mostraria um nível artificialmente alto no passado, porque papel que
    hoje é AA ainda estava contado como AAA lá atrás.

    É exatamente o que o processo manual do Allan (descrito por ele em
    04/08/2026) já evita: ele EMPILHA os ratings por data em vez de
    substituir, e cruza spread × rating por (ticker, data). Validado
    contra o snapshot: a junção as-of (último rating com data <= data do
    spread) reproduz o `ratingMedio` da base dele com **zero
    divergências** onde há cobertura de rating.

    POR QUE INTERVALO, E NÃO UMA LINHA POR DIA
    ------------------------------------------
    Uma tabela dia a dia (470 emissores × ~500 dias úteis) daria ~235 mil
    linhas pra representar algumas centenas de mudanças de rating. Aqui é
    uma linha por MUDANÇA, e a junção vira:

        JOIN issuer_rating_periodo p ON p.issuer_id = d.issuer_id
         AND s.data >= p.data_inicio
         AND (p.data_fim IS NULL OR s.data < p.data_fim)

    `data_fim` NULL = período vigente (aberto).

    Tabela derivada: reconstruída inteira a partir de `issuer_ratings`
    por `issuers.reconstruir_periodos_rating()`. Nunca editada à mão.
    """
    __tablename__ = "issuer_rating_periodo"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issuer_id: Mapped[int] = mapped_column(
        ForeignKey("issuers.id", ondelete="CASCADE"), nullable=False
    )
    # Mesma semântica de IssuerRating.codigo: NULL = período do EMISSOR,
    # preenchido = período daquela EMISSÃO (sobrepõe o do emissor).
    # A resolução é "o mais específico vence" -- ver
    # issuers.rating_em(codigo=...).
    codigo: Mapped[str | None] = mapped_column(String(40))
    data_inicio: Mapped[datetime] = mapped_column(Date, nullable=False)
    # NULL = vigente. Exclusivo: o período vale para data < data_fim.
    data_fim: Mapped[datetime | None] = mapped_column(Date)

    fitch: Mapped[str | None] = mapped_column(String(30))
    sp: Mapped[str | None] = mapped_column(String(30))
    moodys: Mapped[str | None] = mapped_column(String(30))
    # NUNCA NULO -- mesma regra de IssuerRatingAtual.rating_medio.
    rating_medio: Mapped[str] = mapped_column(
        String(10), nullable=False, default=SEM_RATING, server_default=SEM_RATING
    )
    notch_medio: Mapped[int | None] = mapped_column(Integer)
    n_agencias: Mapped[int] = mapped_column(Integer, default=0)

    # 'HISTORICO' | 'DERIVADO' -- e a diferença NÃO é cosmética.
    #
    # HISTORICO: copiado verbatim da view final do Allan (ticker × data ×
    #   ratingMedio). **CONGELADO**: nunca é recalculado nem apagado.
    #   Regra dele, 04/08/2026: "o histórico não deve ser alterado, se
    #   para o ticker x o rating era y na data z, manter, pois qualquer
    #   alteração no histórico geraria uma diferença".
    #
    #   Isso importa porque a base histórica tem ~1,7% de linhas em que o
    #   `ratingMedio` discorda das próprias colunas de agência ao lado
    #   (planilha que ficou defasada). Recalcular "consertaria" essas
    #   linhas e mudaria as curvas de 2025 que ele já analisou e
    #   distribuiu -- o conserto seria pior que o defeito.
    #
    # DERIVADO: calculado a partir de `issuer_ratings` pela regra corrente
    #   (agência sem rating não entra na média; nenhuma agência com rating
    #   = N.A.). É o que vale daqui pra frente, e o único que
    #   `reconstruir_periodos_rating` apaga e reconstrói.
    #
    # Dentro da janela coberta pelo HISTORICO, ele vence -- ver
    # issuers.rating_em().
    origem: Mapped[str] = mapped_column(String(20), default="DERIVADO")

    __table_args__ = (
        UniqueConstraint("issuer_id", "codigo", "data_inicio", "origem",
                         name="uq_rating_periodo_inicio"),
        Index("ix_rating_periodo_issuer_data", "issuer_id", "data_inicio"),
        Index("ix_rating_periodo_codigo_data", "codigo", "data_inicio"),
        Index("ix_rating_periodo_notch", "notch_medio"),
    )


# ---------------------------------------------------------------------------
# Calendário de resultados (28/10/2026, pedido do Allan) -- ver app/calendario.py
# ---------------------------------------------------------------------------
class EntregaResultadoCVM(Base):
    """Uma entrega de ITR ou DFP na CVM (Dados Abertos, arquivos
    `itr_cia_aberta_AAAA` e `dfp_cia_aberta_AAAA`).

    Uma linha por (CNPJ, documento, data de referência), guardando a
    PRIMEIRA entrega: a reapresentação (versão 2, 3...) não é a data em que
    o resultado saiu. É o histórico que estima a data de quem ainda não
    divulgou ("no 3T25 saiu em 06/11/2025") e confirma quem já divulgou.

    Só CNPJs que importam para o Hub (emissores de debênture da base e
    companhias cujo nome casa com a cobertura) -- o arquivo da CVM tem o
    mercado inteiro.
    """
    __tablename__ = "resultados_cvm"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cnpj: Mapped[str] = mapped_column(String(14), nullable=False)      # só dígitos
    codigo_cvm: Mapped[str | None] = mapped_column(String(10))
    denominacao: Mapped[str | None] = mapped_column(String(300))
    documento: Mapped[str] = mapped_column(String(3), nullable=False)  # ITR | DFP
    data_referencia: Mapped[date] = mapped_column(Date, nullable=False)
    data_entrega: Mapped[date] = mapped_column(Date, nullable=False)
    versao: Mapped[int | None] = mapped_column(Integer)
    link: Mapped[str | None] = mapped_column(String(400))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        UniqueConstraint("cnpj", "documento", "data_referencia", name="uq_resultado_cvm"),
        Index("ix_resultado_cvm_ref", "data_referencia"),
    )


class ResultadoConfirmado(Base):
    """Data de divulgação ANUNCIADA pela empresa, digitada por um admin no
    próprio calendário (28/10/2026). Vence a estimativa; perde para a
    entrega de fato (quando a empresa divulga, o que vale é o que saiu)."""
    __tablename__ = "resultados_confirmados"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), nullable=False)
    data_referencia: Mapped[date] = mapped_column(Date, nullable=False)  # fim do trimestre
    data_prevista: Mapped[date] = mapped_column(Date, nullable=False)
    horario: Mapped[str | None] = mapped_column(String(20))   # "antes da abertura", "18h"...
    criado_por: Mapped[str | None] = mapped_column(String(200))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    __table_args__ = (
        UniqueConstraint("company_id", "data_referencia", name="uq_resultado_confirmado"),
    )


class EmpresaTipoCobertura(Base):
    """Como o time cobre a empresa -- Local, Offshore ou Offshore + Local
    (28/10/2026). Vem da lista de datas de resultado que o time revisa a
    cada temporada (importada no calendário) e vira a tag colorida da
    agenda. `status_relatorio` é a marcação da mesma lista ("Em execução",
    "Publicado", "Restrito"), mostrada só na dica e na lista completa."""
    __tablename__ = "empresas_tipo_cobertura"

    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id"), primary_key=True)
    tipo: Mapped[str | None] = mapped_column(String(30))
    status_relatorio: Mapped[str | None] = mapped_column(String(30))
    atualizado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
