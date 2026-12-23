"""Coleta do Busca-Normas da PREVIC pela API pública do BNWeb."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

from previc.catalogo import ErroCatalogo
from previc.modelo import BUSCA_NORMAS, Ato, Documento, Relacao, Situacao
from previc.papeis import definir_papeis
from previc.rede import Cliente
from previc.texto import ano_do_titulo, data_do_titulo, numero_do_titulo

API = "https://previc.bnweb.org/scripts/bnweb/bnmapi.exe"
PORTAL = "https://previc.bnweb.org/bnportal/pt-BR/search"
POR_PAGINA = 200

_ESPECIE = re.compile(
    r"^(?:Instrução Normativa|Resolução|Portaria|Recomendação|Edital)"
    r"(?: Conjunta)?\s+"
)
_ORGAO_PROPRIO = {
    "Decreto": "Presidência da República",
    "Lei Complementar": "Presidência da República",
    "Lei Ordinária": "Presidência da República",
    "Ofício Circular": "Previc",
    "Portaria Ministério da Fazenda": "MF",
}
_FIM_DA_VIGENCIA = {"revogada", "revogado", "tornada sem efeito por"}


def url_anexo(cod_anexo: int) -> str:
    """Endereço do PDF na API, a única área liberada pelo robots.txt."""
    return f"{API}?router=upload/{cod_anexo}"


def orgao_do_tipo(tipo: str) -> str:
    """Órgão que o próprio nome do tipo informa."""
    return _ORGAO_PROPRIO.get(tipo) or _ESPECIE.sub("", tipo)


def situacao_das_relacoes(relacoes: Sequence[Relacao]) -> Situacao:
    """Situação conforme as relações que o portal informa."""
    sofridas = {r.tipo.strip().lower() for r in relacoes if r.direcao == 1}
    if sofridas & _FIM_DA_VIGENCIA:
        return "revogado"
    return "alterado" if sofridas else "vigente"


def _data(valor: object) -> date | None:
    try:
        return datetime.strptime(str(valor or ""), "%d/%m/%Y").date()  # noqa: DTZ007
    except ValueError:
        return None


def _iso(valor: date | None) -> str:
    return valor.isoformat() if valor else ""


def _limpo(valor: object) -> str:
    return " ".join(str(valor or "").split())


def converter_registro(r: Mapping[str, Any]) -> Ato:
    """Ato do catálogo a partir de um registro da API.

    A data do título prevalece sobre o campo de data, que tem erros de
    digitação. Anexos e links com `cod_fonte` pertencem a outro ato.
    """
    titulo = _limpo(r["titulo"])
    campo, publicacao = _data(r.get("data_documento")), _data(r.get("data_processo"))
    data = data_do_titulo(titulo) or campo
    ano = ano_do_titulo(titulo)
    divergencia = ""
    if ano and campo and campo.year != ano:
        divergencia = (
            f"o título indica {ano}; o cadastro do portal traz {campo:%d/%m/%Y}"
        )
    if ano is None:
        referencia = data or publicacao
        ano = referencia.year if referencia else 0
    relacoes = tuple(
        Relacao(
            tipo=_limpo(a["alteracao"]),
            direcao=int(a["direcao"]),
            alvo_id=f"bn{a['cod_acervo']}",
            alvo_titulo=re.sub(r"\s+\d{2}/\d{2}/\d{4}$", "", _limpo(a["nome"])),
        )
        for a in r.get("andamentos") or ()
    )
    documentos = tuple(
        Documento(
            id=str(a["cod_anexo"]),
            descricao=_limpo(a.get("descricao")),
            arquivo=_limpo(a.get("arquivo")),
            url=url_anexo(a["cod_anexo"]),
        )
        for a in r.get("anexos") or ()
        if not a.get("cod_fonte")
    )
    tipo = _limpo(r["nome_especie"])
    ato = Ato(
        id=f"bn{r['codigo']}",
        origem=BUSCA_NORMAS,
        tipo=tipo,
        orgao=orgao_do_tipo(tipo),
        numero=numero_do_titulo(titulo),
        titulo=titulo,
        ementa=_limpo(r.get("ementa")),
        data=_iso(data),
        data_publicacao=_iso(publicacao),
        ano=ano,
        situacao=situacao_das_relacoes(relacoes),
        url=f"{PORTAL}/{r['codigo']}",
        links=tuple(
            _limpo(x.get("url"))
            for x in r.get("links") or ()
            if not x.get("cod_fonte") and x.get("url")
        ),
        relacoes=relacoes,
        documentos=documentos,
        divergencia=divergencia,
    )
    return definir_papeis(ato)


def coletar(cliente: Cliente) -> tuple[Ato, ...]:
    """Todos os atos do portal; falha se a contagem não fechar com o total."""
    por_id: dict[str, Ato] = {}
    pagina, paginas, total = 1, 1, 0
    while pagina <= paginas:
        dados = cliente.json(
            API,
            {
                "router": "search",
                "page": str(pagina),
                "limit": str(POR_PAGINA),
                "sort": "codigo asc",
                "expand": "links,anexos,andamentos",
                "fields": "codigo,titulo,ementa,nome_especie,numero,"
                "data_processo,data_documento",
                "exp": "",
                "exp_default": "^(ACP/TIPO)",
            },
        )
        try:
            total = int(dados["pagination"]["total"])
            paginas = int(dados["pagination"]["page_count"])
            atos = [converter_registro(r) for r in dados["data"]]
        except (KeyError, TypeError, ValueError) as erro:
            raise ErroCatalogo(
                f"Busca-Normas: resposta em formato inesperado ({erro!r})"
            ) from erro
        por_id.update((a.id, a) for a in atos)
        pagina += 1
    if len(por_id) != total or not total:
        raise ErroCatalogo(
            f"Busca-Normas: o portal informa {total} atos e enviou {len(por_id)}"
        )
    return tuple(por_id.values())
