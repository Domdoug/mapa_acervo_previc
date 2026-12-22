from dataclasses import replace

import pytest

from previc.modelo import Ato, Documento
from previc.papeis import definir_papeis
from previc.texto import numero_do_titulo

BASE = Ato(
    id="bn1",
    origem="busca-normas",
    tipo="",
    orgao="",
    numero="",
    titulo="",
    ementa="",
    data="",
    data_publicacao="",
    ano=2025,
    situacao="vigente",
    url="",
)


def _papeis(titulo: str, *descricoes: str) -> list[str]:
    documentos = tuple(Documento(str(i), d, "", "") for i, d in enumerate(descricoes))
    numero = numero_do_titulo(titulo)
    ato = replace(BASE, titulo=titulo, numero=numero, documentos=documentos)
    papeis: list[str] = [d.papel for d in definir_papeis(ato).documentos]
    assert papeis.count("principal") == 1
    return papeis


def test_resolucao_23_usa_consolidada() -> None:
    casos = {
        "Versão COMPILADA até 17/12/2025": "versao",
        "Versão CONSOLIDADA até 17/12/2025": "principal",
        "Anexo I - PLANO DE CONTAS": "anexo",
        "Anexo IV - INFORMAÇÕES EXTRACONTÁBEIS": "anexo",
        "Alterações da Resolução Previc nº 26, de 2025": "apoio",
        "Alterações da Resolução Previc nº 24, de 2023": "apoio",
        "Nota Explicativa: Revogações de normativos implicitamente": "apoio",
        "4ª Retificação - 31/10/2024": "retificacao",
        "2ª retificação - 19/09/2023": "retificacao",
        "Publicação original": "versao",
    }
    titulo = "Resolução Previc n.º 23, de 14 de agosto de 2023"
    assert _papeis(titulo, *casos) == list(casos.values())


@pytest.mark.parametrize(
    ("titulo", "descricoes", "papeis"),
    [
        pytest.param(
            "Resolução Previc n.º 26, de 16 de dezembro de 2025",
            [
                "Resolução Previc nº 26, de 16 de dezembro de 2025",
                "Resolução Previc nº 23, de 2023 - versão COMPILADA até 17/12/2025",
                "Resolução Previc nº 23, de 2023 - versão CONSOLIDADA até 17/12/2025",
            ],
            ["principal", "apoio", "apoio"],
            id="resolucao-26-nao-usa-consolidada-da-23",
        ),
        pytest.param(
            "Portaria Previc n.º 995, de 21 de outubro de 2025",
            [
                "Portaria Previc nº 995, de 21 de outubro de 2025",
                "Portaria Previc nº 875, de 14 de outubro de 2024 - CONSOLIDADA",
            ],
            ["principal", "apoio"],
            id="portaria-995-nao-usa-consolidada-da-875",
        ),
        pytest.param(
            "Resolução CMN n.º 5.202, de 27 de março de 2025",
            ["", "Resolução CMN n° 4.994 de 24/3/2022 CONSOLIDADA"],
            ["principal", "apoio"],
            id="cmn-5202-nao-usa-consolidada-da-4994",
        ),
        pytest.param(
            "Resolução CMN n.º 4.994, de 24 de março 2022",
            ["", "Resolução CMN n° 4.994 de 24/3/2022 CONSOLIDADA"],
            ["versao", "principal"],
            id="cmn-4994-usa-a-propria-consolidada",
        ),
        pytest.param(
            "Portaria Previc n.º 835, de 1º de dezembro de 2020",
            [
                "",
                "art. 10 revogado pela Portaria Previc nº 262, de 16 de abril de 2024",
                "Consolidada com revogação parcial da Portaria nº 262, de 2024",
            ],
            ["versao", "apoio", "principal"],
            id="portaria-835",
        ),
        pytest.param(
            "Resolução Previc n.º 7, de 23 de março de 2022",
            [
                "Parecer de Dispensa de AIR",
                "RESOLUÇÃO PREVIC Nº 7, DE 23 DE março DE 2022",
            ],
            ["apoio", "principal"],
            id="parecer-listado-primeiro",
        ),
        pytest.param(
            "Portaria Previc n.º 227, de 17 de março de 2026",
            [
                "RETIFICAÇÃO DA PORTARIA 227, DE 17 DE MARÇO DE 2026",
                "Portaria Previc Nº 227, DE 17 DE março DE 2026",
            ],
            ["retificacao", "principal"],
            id="retificacao-listada-primeiro",
        ),
        pytest.param(
            "Resolução Conjunta Previc/ANS n.º 1, de 18 de janeiro de 2023",
            [
                "Res. Conjunta 522, de 2022 - ANULADA",
                "Resolução válida",
                "Despacho de anulação da Res. 522, de 2022",
            ],
            ["apoio", "principal", "apoio"],
            id="conjunta-usa-resolucao-valida",
        ),
        pytest.param(
            "Resolução CNPC n.º 50, de 16 de fevereiro de 2022",
            ["Com alterações pela RESOLUÇÃO CNPC/MPS nº 65, de 13/05/2026", ""],
            ["principal", "versao"],
            id="cnpc-50-usa-texto-com-alteracoes",
        ),
        pytest.param(
            "Resolução CGPC n.º 2, de 27 de fevereiro de 2003",
            [
                "RESOLUÇÃO CGPC N° 1, DE 27 DE FEVEREIRO DE 2003",
                "RETFICAÇÃO - RESOLUÇÃO CGPC Nº 1 DE 27 DE FEVEREIRO DE 2003",
            ],
            ["principal", "retificacao"],
            id="numero-errado-no-original",
        ),
        pytest.param(
            "Portaria Previc n.º 354, de 6 de maio de 2026",
            ["PORTARIA PREVIC N° 354, DE 6 DE MAIO DE 2026", "Retifcação"],
            ["principal", "retificacao"],
            id="retificacao-com-erro-de-digitacao",
        ),
        pytest.param(
            "Portaria Previc n.º 131, de 11 de fevereiro de 2026",
            [
                "PORTARIA PREVIC Nº 131, DE 11 DE FEVEREIRO DE 2026",
                "Retificando: Portaria Previc Nº 181, DE 26 DE fevereiro DE 2026",
            ],
            ["principal", "retificacao"],
            id="retificando",
        ),
        pytest.param(
            "Resolução Previc n.º 22, de 15 de junho de 2023",
            ["Publicação original", "Correção da numeração de publicação"],
            ["principal", "retificacao"],
            id="correcao-da-numeracao",
        ),
        pytest.param(
            "Portaria Previc n.º 578, de 29 de julho de 2026",
            [
                "",
                "Portaria Republicada no Diário Oficial em 18/11/2026 - correção art. 12",
            ],
            ["versao", "principal"],
            id="republicada-substitui-a-original",
        ),
        pytest.param(
            "Portaria Previc n.º 690, de 06 de julho de 2017",
            [
                "Portaria n° 690, de 06 de julho de 2017",
                "Retificada - Portaria n° 690, de 6 de julho de 2017 Retificada",
            ],
            ["versao", "principal"],
            id="texto-integral-retificado",
        ),
        pytest.param(
            "Portaria Previc n.º 1.121, de 1º de dezembro de 2025",
            [
                "PORTARIA PREVIC Nº 1.121, DE 1º DE DEZEMBRO DE 2025",
                "Convalidação da Portaria nº 1.121, de 1º de dezembro de 2025",
            ],
            ["principal", "apoio"],
            id="convalidacao",
        ),
        pytest.param(
            "Portaria Previc n.º 960, de 25 de outubro de 2023",
            ["Lista de Segmentação para 2024", ""],
            ["anexo", "principal"],
            id="lista-e-anexo",
        ),
        pytest.param(
            "Portaria Previc n.º 107, de 4 de fevereiro de 2025",
            ["PORTARIA PREVIC Nº 107, DE 2025", "PORTARIA PREVIC Nº 107, DE 2025"],
            ["principal", "versao"],
            id="arquivo-repetido",
        ),
    ],
)
def test_casos_reais(titulo: str, descricoes: list[str], papeis: list[str]) -> None:
    assert _papeis(titulo, *descricoes) == papeis


@pytest.mark.parametrize("descricao", ["", "Anexo único", "Parecer", "Retificação"])
def test_documento_unico_e_sempre_principal(descricao: str) -> None:
    assert _papeis("Portaria nº 5, de 2020", descricao) == ["principal"]


def test_ato_sem_documento_fica_como_esta() -> None:
    assert definir_papeis(BASE) == BASE
