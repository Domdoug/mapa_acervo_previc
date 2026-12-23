from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from exemplos import ATO_1020
from falsos import ClienteFalso
from previc.baixar import baixar
from previc.converter import caminho_md, converter_ato
from previc.diario_oficial import ErroDiarioOficial, pagina_para_guardar
from previc.modelo import Documento

URL = "https://www.in.gov.br/web/dou/-/portaria-n-884"
PAGINA = """<html><body><nav><p>Menu do site</p></nav>
<div class="texto-dou"><p class="identifica">PORTARIA Nº 884</p>
<p class="dou-paragraph">Art. 1º Aprovar o estatuto da Fundação.</p>
<p class="assina">FULANO</p></div>
<script>alert(1)</script><p>Este conteúdo não substitui o publicado.</p>
</body></html>""".encode()


def test_pagina_do_diario_vira_texto_do_ato(tmp_path: Path) -> None:
    doc = Documento(
        "alternativo", "texto do Diário Oficial", "portaria-n-884.html", URL
    )
    ato = replace(ATO_1020, documentos=(doc,))
    (baixado,), falhas = baixar(
        ClienteFalso({URL: PAGINA}), tmp_path, [ato], date(2026, 12, 23)
    )
    assert not falhas
    assert not converter_ato(tmp_path, baixado)
    texto = (tmp_path / caminho_md(baixado, baixado.documentos[0])).read_text("utf-8")
    assert "**Art. 1º** Aprovar o estatuto da Fundação." in texto
    assert f'fonte: "{URL}"' in texto
    assert 'versao_texto: "publicação original, texto do Diário Oficial"' in texto
    assert "Menu do site" not in texto
    assert "não substitui" not in texto


def test_pagina_sem_o_ato_e_erro() -> None:
    with pytest.raises(ErroDiarioOficial):
        pagina_para_guardar(
            b"<html><body><p>Em manuten\xc3\xa7\xc3\xa3o</p></body></html>"
        )
