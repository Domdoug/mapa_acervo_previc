from typing import Any

import pytest

from falsos import ClienteFalso, resposta_busca_normas
from previc.busca_normas import (
    coletar,
    converter_registro,
    orgao_do_tipo,
    situacao_das_relacoes,
    url_anexo,
)
from previc.catalogo import ErroCatalogo
from previc.modelo import Relacao


def _registro(codigo: int) -> dict[str, Any]:
    registros: list[dict[str, Any]] = resposta_busca_normas()["data"]
    return next(r for r in registros if r["codigo"] == codigo)


def test_registro_ignora_anexos_e_links_de_outros_atos() -> None:
    ato = converter_registro(_registro(2266))
    assert [d.id for d in ato.documentos] == ["2628"]
    assert len(ato.links) == 1
    assert (ato.id, ato.orgao, ato.numero) == ("bn2266", "Previc", "1018")
    assert ato.data_publicacao == "2026-12-21"
    assert ato.url == "https://previc.bnweb.org/bnportal/pt-BR/search/2266"
    assert ato.documentos[0].url == url_anexo(2628)
    assert ato.relacoes == (
        Relacao("Revoga", 0, "bn1378", "Portaria Previc 214, de 12 de março de 2026"),
    )


def test_ano_vem_do_titulo_e_divergencia_e_registrada() -> None:
    ato = converter_registro(_registro(258))
    assert (ato.ano, ato.data) == (2002, "2002-12-23")
    assert ato.divergencia == (
        "o título indica 2002; o cadastro do portal traz 23/12/2022"
    )


def test_sem_ano_no_titulo_usa_o_campo_de_data() -> None:
    ato = converter_registro(_registro(865))
    assert (ato.ano, ato.data, ato.numero) == (2025, "2025-06-13", "")


def test_ato_sem_anexo_proprio() -> None:
    ato = converter_registro(_registro(1555))
    assert ato.documentos == ()
    assert ato.links[0].startswith("http://intraprevic/")


def test_campos_opcionais_podem_faltar() -> None:
    registro = {
        k: v
        for k, v in _registro(2265).items()
        if k not in ("anexos", "links", "andamentos", "ementa", "data_processo")
    }
    ato = converter_registro(registro)
    assert (ato.documentos, ato.links, ato.ementa) == ((), (), "")


def _sofreu(*tipos: str) -> list[Relacao]:
    return [Relacao(t, 1, "bn1", "x") for t in tipos]


@pytest.mark.parametrize(
    ("relacoes", "situacao"),
    [
        ([], "vigente"),
        ([Relacao("Revoga", 0, "bn1", "x")], "vigente"),
        (_sofreu("Alterada"), "alterado"),
        (_sofreu("Revogada Parcialmente"), "alterado"),
        (_sofreu("Alterada", "Revogada"), "revogado"),
        (_sofreu("Tornada Sem Efeito Por"), "revogado"),
    ],
)
def test_situacao(relacoes: list[Relacao], situacao: str) -> None:
    assert situacao_das_relacoes(relacoes) == situacao


@pytest.mark.parametrize(
    ("tipo", "orgao"),
    [
        ("Portaria Previc", "Previc"),
        ("Lei Complementar", "Presidência da República"),
        ("Decreto", "Presidência da República"),
        ("Ofício Circular", "Previc"),
        ("Portaria Ministério da Fazenda", "MF"),
        ("Instrução Normativa Conjunta SPC/ANS", "SPC/ANS"),
        ("Resolução CNSP", "CNSP"),
    ],
)
def test_orgao(tipo: str, orgao: str) -> None:
    assert orgao_do_tipo(tipo) == orgao


def test_coleta_completa() -> None:
    assert len(coletar(ClienteFalso(busca_normas=resposta_busca_normas()))) == 7


def test_coleta_incompleta_falha() -> None:
    dados = resposta_busca_normas()
    dados["pagination"]["total"] = 9
    with pytest.raises(ErroCatalogo, match=r"9.*7"):
        coletar(ClienteFalso(busca_normas=dados))


def test_resposta_sem_os_campos_esperados_falha() -> None:
    with pytest.raises(ErroCatalogo, match="formato"):
        coletar(ClienteFalso(busca_normas={"outra": "coisa"}))


def test_registro_ja_traz_os_papeis() -> None:
    ato = converter_registro(_registro(49))
    principais = [d.id for d in ato.documentos if d.papel == "principal"]
    assert principais == ["1539"]
