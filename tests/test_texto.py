from dataclasses import replace
from datetime import date

import pytest

from exemplos import ATO_1020, ORIENTACAO_3
from previc.modelo import Documento
from previc.texto import (
    ano_do_titulo,
    data_do_titulo,
    nome_base,
    nome_documento,
    numero_do_titulo,
    slug,
)


def test_slug_sem_acento_e_sem_corte_no_meio_da_palavra() -> None:
    assert slug("Resolução CNPC nº 30/2018") == "resolucao-cnpc-n-30-2018"
    assert slug("palavra comprida demais", 12) == "palavra"


@pytest.mark.parametrize(
    ("titulo", "numero"),
    [
        ("Portaria Previc n.º 1.020, de 15 de dezembro de 2026", "1020"),
        ("Lei Complementar nº 109, de 29 de maio de 2001", "109"),
        ("Orientação nº 3/2026/DRPPS/SRPC-MPS, de 13 de outubro de 2026.", "3"),
        ("Nota Técnica 123/2023/MPS", "123"),
        ("Portaria Previc n.º 1.226. de 26 de dezembro de 2025", "1226"),
        ("Parecer nº 00365/2026/CONJUR-MPS/CGU/AGU, de 28 de julho de 2026", "365"),
        ("Edital Previc n.º Acordo de Cooperação Técnica", ""),
    ],
)
def test_numero_do_titulo(titulo: str, numero: str) -> None:
    assert numero_do_titulo(titulo) == numero


def test_data_do_titulo() -> None:
    assert data_do_titulo(ATO_1020.titulo) == date(2026, 12, 15)
    assert data_do_titulo("Portaria MPS nº 2, de 1º de março de 2008") == date(
        2008, 3, 1
    )
    assert data_do_titulo("Resolução CMN n.º 4.994, de 24 de março 2022") == date(
        2022, 3, 24
    )
    assert data_do_titulo("Portaria nº 9, de 31 de fevereiro de 2020") is None


def test_ano_do_titulo() -> None:
    assert ano_do_titulo("Portaria Previc n.º 1.024, de 4 de novembto de2025") == 2025
    assert ano_do_titulo("Edital Previc n.º Acordo de Cooperação Técnica") is None
    # O último ano é o do ato; os anteriores são citações.
    assert ano_do_titulo("Aditivo ao Acordo nº 138/2023, de 2 de maio de 2025") == 2025


def test_nome_base() -> None:
    assert nome_base(ATO_1020) == "portaria-previc-1020-2026-12-15-bn2265"
    assert nome_base(ORIENTACAO_3) == ORIENTACAO_3.id


def test_nome_documento_e_valido_curto_e_unico_no_windows() -> None:
    longa = 'Anexo: "Função/Uso?" ' * 20
    principal, a, b = (
        nome_documento(ATO_1020, d)
        for d in (
            ATO_1020.documentos[0],
            Documento(id="1", descricao=longa, arquivo="", url="", papel="anexo"),
            Documento(id="2", descricao=longa, arquivo="", url="", papel="anexo"),
        )
    )
    assert principal == nome_base(ATO_1020)
    assert len({principal, a, b}) == 3
    for nome in (principal, a, b):
        assert len(nome) <= 150
        assert not set('<>:"/\\|?*') & set(nome)


def test_nome_base_de_ato_longo_fica_curto() -> None:
    ato = replace(ORIENTACAO_3, id=slug("nota " * 80))
    assert len(nome_base(ato)) <= 100
