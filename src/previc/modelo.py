"""Tipos de dados do acervo."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

type Papel = Literal["principal", "versao", "anexo", "retificacao", "apoio"]
type Situacao = Literal["vigente", "alterado", "revogado", "a-confirmar"]

PAPEIS: tuple[Papel, ...] = ("principal", "versao", "anexo", "retificacao", "apoio")
SITUACOES: tuple[Situacao, ...] = ("vigente", "alterado", "revogado", "a-confirmar")

BUSCA_NORMAS = "busca-normas"
COMPLEMENTAR = "complementar"
# Documento indicado em `correcoes.toml` para ato sem arquivo no portal.
ALTERNATIVO = "alternativo"


@dataclass(frozen=True)
class Documento:
    """Um arquivo do ato. `caminho` e seguintes só existem após o download."""

    id: str
    descricao: str
    arquivo: str
    url: str
    papel: Papel = "principal"
    caminho: str = ""
    sha256: str = ""
    bytes: int = 0
    baixado_em: str = ""
    anteriores: tuple[str, ...] = ()


@dataclass(frozen=True)
class Relacao:
    """Ligação com outro ato; `direcao` 1 quando este ato sofreu o efeito."""

    tipo: str
    direcao: int
    alvo_id: str
    alvo_titulo: str


@dataclass(frozen=True)
class Ato:
    """Um ato normativo do catálogo. Datas em AAAA-MM-DD ou vazias."""

    id: str
    origem: str
    tipo: str
    orgao: str
    numero: str
    titulo: str
    ementa: str
    data: str
    data_publicacao: str
    ano: int
    situacao: Situacao
    url: str
    links: tuple[str, ...] = ()
    relacoes: tuple[Relacao, ...] = ()
    documentos: tuple[Documento, ...] = ()
    ausente: bool = False
    divergencia: str = ""


@dataclass(frozen=True)
class Falha:
    """Pendência de uma etapa: `catalogar`, `baixar` ou `converter`."""

    ato_id: str
    documento_id: str
    etapa: str
    motivo: str


@dataclass(frozen=True)
class Filtro:
    """Recorte do catálogo; campo vazio não filtra."""

    tipo: str = ""
    ano: int | None = None
    numero: str = ""
    origem: str = ""
