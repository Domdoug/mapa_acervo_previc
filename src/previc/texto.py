"""Leitura de títulos e formação de nomes de arquivo."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from previc.modelo import BUSCA_NORMAS, Ato, Documento

MESES = (
    "janeiro",
    "fevereiro",
    "marco",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
)
_ANO = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
_NUMERO = r"(\d{1,3}(?:\.\d{3})+|\d+)"
_COM_ROTULO = re.compile(rf"\bn\s?(?:\.\s?)?[oº°]?[.\s]*{_NUMERO}")
_SOLTO = re.compile(rf"(?<![\d.]){_NUMERO}")
_DATA = re.compile(r"(\d{1,2})[oº°]?\s+de\s+([a-z]+)\s+(?:de\s*)?((?:19|20)\d{2})")


def sem_acento(texto: str) -> str:
    """Minúsculas sem acentos; mantém º e ° como `o`."""
    decomposto = unicodedata.normalize("NFKD", texto.replace("°", "º"))
    return "".join(c for c in decomposto if not unicodedata.combining(c)).lower()


def slug(texto: str, maximo: int = 100) -> str:
    """Texto em minúsculas, dígitos e hífens, cortado entre palavras."""
    limpo = re.sub(r"[ºª°]", "", texto)
    limpo = re.sub(r"[^a-z0-9]+", "-", sem_acento(limpo)).strip("-")
    if len(limpo) <= maximo:
        return limpo
    corte = limpo[: maximo + 1].rfind("-")
    return limpo[: corte if corte > 0 else maximo]


def numero_do_titulo(titulo: str) -> str:
    """Número do ato sem pontos nem zeros à esquerda; vazio se não houver."""
    texto = sem_acento(titulo)
    achado = _COM_ROTULO.search(texto)
    if achado is None:
        if re.search(r"\bn\s?\.?\s?o\b", texto):
            return ""
        achado = _SOLTO.search(texto)
    return str(int(achado.group(1).replace(".", ""))) if achado else ""


def data_do_titulo(titulo: str) -> date | None:
    """Última data por extenso do título, se for válida."""
    datas = _DATA.findall(sem_acento(titulo))
    if not datas:
        return None
    dia, mes, ano = datas[-1]
    try:
        return date(int(ano), MESES.index(mes) + 1, int(dia))
    except ValueError:
        return None


def ano_do_titulo(titulo: str) -> int | None:
    """Último ano citado no título, que é o do próprio ato."""
    anos = _ANO.findall(titulo)
    return int(anos[-1]) if anos else None


def nome_base(ato: Ato) -> str:
    """Nome do ato nos arquivos, sem extensão."""
    if ato.origem != BUSCA_NORMAS:
        return slug(ato.id)
    partes = (slug(ato.tipo, 60), ato.numero, ato.data, ato.id)
    return "-".join(p for p in partes if p)


def nome_documento(ato: Ato, doc: Documento) -> str:
    """Nome do arquivo do documento, sem extensão."""
    base = nome_base(ato)
    if doc.papel == "principal":
        return base
    descricao = slug(doc.descricao or doc.arquivo, 40)
    return f"{base}--{descricao}-{slug(doc.id, 12)}"
