"""Ato publicado como página no site do Diário Oficial da União."""

from __future__ import annotations

from typing import cast

from lxml import etree, html

from previc.banco_central import montar_pagina

SITE = "https://www.in.gov.br/"


class ErroDiarioOficial(ValueError):
    """Página do Diário Oficial sem o texto do ato."""


def pagina_para_guardar(resposta: bytes) -> bytes:
    """Página só com o texto do ato, sem menus nem programas do site."""
    try:
        documento = html.fromstring(resposta.decode("utf-8", errors="replace"))
    except (etree.ParserError, ValueError) as erro:
        raise ErroDiarioOficial("resposta inesperada do Diário Oficial") from erro
    areas = cast("list[html.HtmlElement]", documento.xpath('//div[@class="texto-dou"]'))
    if not areas or not areas[0].text_content().strip():
        raise ErroDiarioOficial("a página do Diário Oficial não trouxe o ato")
    etree.strip_elements(areas[0], "script", with_tail=False)
    return montar_pagina(html.tostring(areas[0], encoding="unicode", with_tail=False))
