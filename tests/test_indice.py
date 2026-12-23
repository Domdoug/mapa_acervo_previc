import json
from dataclasses import replace
from pathlib import Path

import pytest

from exemplos import ATO_1020, ORIENTACAO_3
from previc.catalogo import gravar_atos
from previc.cli import ATOS, main
from previc.converter import caminho_md
from previc.indice import ErroIndice, buscar, indexar
from previc.modelo import Ato, Documento, Filtro

RES_23 = replace(
    ATO_1020,
    id="bn49",
    tipo="Resolução Previc",
    numero="23",
    titulo="Resolução Previc n.º 23, de 14 de agosto de 2023",
    ementa="Estabelece procedimentos.",
    data="2023-08-14",
    ano=2023,
    situacao="alterado",
    documentos=(
        Documento("1", "Versão CONSOLIDADA", "a.pdf", "u1"),
        Documento("2", "Versão COMPILADA", "b.pdf", "u2", papel="versao"),
        Documento("3", "Nota", "c.pdf", "u3", papel="apoio"),
        Documento("4", "Anexo I", "d.pdf", "u4", papel="anexo"),
    ),
)
COLETANEA = replace(ORIENTACAO_3, id="coletanea", tipo="Coletânea", titulo="Coletânea")

CORPO_23 = """\
Preâmbulo da norma.

## CAPÍTULO I – DAS REGRAS

~~Art. 4º A Previc publicará a relação até o dia 30 de junho.~~

**Art. 4º** A Previc publicará a relação até o dia 31 de agosto. ~~Texto velho.~~

§ 1º Regra de enquadramento.

**Art. 48.** A duração do passivo corresponde à média ponderada dos fluxos.

I - fluxo de caixa\\_futuro;

| Prazo | Taxa |
| --- | --- |
| 1 | 6,58 |

## ANEXO I

Fórmula do passivo e da duração.
"""


def _gravar(raiz: Path, ato: Ato, corpos: dict[str, str]) -> None:
    for doc in ato.documentos:
        arquivo = raiz / caminho_md(ato, doc)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        cabeca = f'---\ntitulo: "{ato.titulo}"\nversao_texto: "V{doc.id}"\n---\n\n'
        ligacoes = "[PDF original](x.pdf)\n\n- Anexo: [Lista](y.md)\n\n"
        texto = f"{cabeca}# {ato.titulo}\n\n{ligacoes}{corpos.get(doc.id, '')}"
        arquivo.write_text(texto, encoding="utf-8", newline="\n")


@pytest.fixture
def raiz(tmp_path: Path) -> Path:
    _gravar(
        tmp_path,
        RES_23,
        {
            "1": CORPO_23,
            "2": "**Art. 48.** Duração do passivo compilada.\n",
            "3": "Nota sobre a duração do passivo.\n",
            "4": "Conta de provisões matemáticas.\n",
        },
    )
    _gravar(
        tmp_path,
        ATO_1020,
        {"2627": "**Art. 1º** O passivo terá prazo; a duração será anual.\n"},
    )
    _gravar(tmp_path, COLETANEA, {"pdf": "Duração do passivo na coletânea.\n"})
    atos = (RES_23, ATO_1020, COLETANEA)
    gravar_atos(tmp_path / ATOS, atos)
    assert indexar(tmp_path, atos) > 5
    return tmp_path


def test_ignora_acento_e_mostra_artigo(raiz: Path) -> None:
    primeiro = buscar(raiz, "duracao do passivo")[0]
    assert (primeiro.ato_id, primeiro.dispositivo) == ("bn49", "Art. 48")
    assert (primeiro.situacao, primeiro.versao) == ("alterado", "V1")
    assert "duração do passivo" in primeiro.trecho
    assert (raiz / primeiro.caminho).exists()


def test_frase_exata_vem_antes_de_termos_soltos(raiz: Path) -> None:
    achados = [(r.ato_id, r.dispositivo) for r in buscar(raiz, "duração do passivo")]
    assert achados[0] == ("bn49", "Art. 48")
    assert ("bn2265", "Art. 1º") in achados


def test_trecho_do_artigo_inclui_paragrafos_e_incisos(raiz: Path) -> None:
    (r,) = buscar(raiz, "regra de enquadramento")
    assert r.dispositivo == "Art. 4º"
    (r,) = buscar(raiz, "caixa_futuro")
    assert r.dispositivo == "Art. 48"
    (r,) = buscar(raiz, "6,58")
    assert r.dispositivo == "Art. 48"


def test_redacao_anterior_so_com_opcao(raiz: Path) -> None:
    assert buscar(raiz, "30 de junho") == ()
    (r,) = buscar(raiz, "30 de junho", redacao_anterior=True)
    assert (r.redacao_anterior, r.dispositivo) == (True, "Art. 4º")
    assert buscar(raiz, "texto velho") == ()
    (r,) = buscar(raiz, "31 de agosto", redacao_anterior=True)
    assert not r.redacao_anterior


def test_versoes_apoio_e_coletanea_so_com_tudo(raiz: Path) -> None:
    padrao = {r.caminho for r in buscar(raiz, "duração do passivo")}
    tudo = {r.caminho for r in buscar(raiz, "duração do passivo", tudo=True)}
    assert len(tudo - padrao) == 3
    # Anexo é parte da norma e entra na busca comum.
    assert buscar(raiz, "provisões matemáticas")


def test_titulo_e_ementa_sao_pesquisaveis(raiz: Path) -> None:
    (r,) = buscar(raiz, "resolução previc 23")
    assert r.ato_id == "bn49"
    (r,) = buscar(raiz, "penalidade pecuniária")
    assert r.ato_id == "bn2265"


@pytest.mark.parametrize(
    "consulta", ["art. 4º", "23/2023", '"', "a AND", "taxa -real", "(", "*", "   "]
)
def test_consulta_com_pontuacao_nao_quebra(raiz: Path, consulta: str) -> None:
    buscar(raiz, consulta)


def test_filtros_por_tipo_ano_e_situacao(raiz: Path) -> None:
    def ids(filtro: Filtro, situacao: str = "") -> set[str]:
        achados = buscar(raiz, "duração passivo", filtro, situacao=situacao)
        return {r.ato_id for r in achados}

    assert ids(Filtro()) == {"bn49", "bn2265"}
    assert ids(Filtro(tipo="resolucao previc")) == {"bn49"}
    assert ids(Filtro(ano=2026)) == {"bn2265"}
    assert ids(Filtro(numero="1.020")) == {"bn2265"}
    assert ids(Filtro(), "alterado") == {"bn49"}


def test_limite(raiz: Path) -> None:
    assert len(buscar(raiz, "passivo", tudo=True, limite=2)) == 2


def test_reindexar_substitui_o_indice(raiz: Path) -> None:
    indexar(raiz, (ATO_1020,))
    assert {r.ato_id for r in buscar(raiz, "passivo")} == {"bn2265"}


def test_sem_indice(tmp_path: Path) -> None:
    with pytest.raises(ErroIndice, match="previc indexar"):
        buscar(tmp_path, "x")


def test_sem_indice_orienta_a_indexar(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--raiz", str(tmp_path), "buscar", "x"]) == 2
    assert "previc indexar" in capsys.readouterr().err


def test_json_e_valido_e_sem_marcacao(
    raiz: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--raiz", str(raiz), "indexar"]) == 0
    capsys.readouterr()
    argumentos = ["buscar", "duração", "do", "passivo", "--json"]
    assert main(["--raiz", str(raiz), *argumentos]) == 0
    dados = json.loads(capsys.readouterr().out)
    assert dados[0]["ato_id"] == "bn49"
    assert not any("**" in r["trecho"] or "~~" in r["trecho"] for r in dados)


def test_busca_em_texto_mostra_situacao_e_caminho(
    raiz: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--raiz", str(raiz), "buscar", "média ponderada"]) == 0
    saida = capsys.readouterr().out
    assert "Resolução Previc n.º 23" in saida
    assert "alterado" in saida
    assert "Art. 48" in saida
    assert "normas/resolucao-previc/2023/" in saida
    assert main(["--raiz", str(raiz), "buscar", "inexistente"]) == 0
    assert "Nada encontrado" in capsys.readouterr().out


def test_redacao_anterior_tem_limite_proprio(tmp_path: Path) -> None:
    artigos = "\n\n".join(f"**Art. {n}º** O prazo vale." for n in range(1, 9))
    corpo = f"{artigos}\n\n~~Art. 9º O prazo antigo.~~\n"
    _gravar(tmp_path, ATO_1020, {ATO_1020.documentos[0].id: corpo})
    indexar(tmp_path, [ATO_1020])
    achados = buscar(tmp_path, "prazo", redacao_anterior=True, limite=2)
    assert [a.redacao_anterior for a in achados] == [False, False, True]


@pytest.mark.parametrize("consulta", ["artigo 4", "art 4o", "Art. 4", "art. 4º"])
def test_formas_de_citar_o_artigo(raiz: Path, consulta: str) -> None:
    assert buscar(raiz, consulta)[0].dispositivo == "Art. 4º"


@pytest.mark.parametrize(
    "consulta",
    [
        "Resolução Previc 1467/2022",
        "resolucao previc nº 1.467, de 2022",
        "Resolução 1467",
        "Resolução Previc 1.467 2022",
    ],
)
def test_nome_do_ato_traz_o_proprio_ato_primeiro(tmp_path: Path, consulta: str) -> None:
    alvo = replace(
        RES_23,
        id="alvo",
        numero="1467",
        ano=2022,
        titulo="Resolução Previc n.º 1.467, de 2 de junho de 2022",
        documentos=RES_23.documentos[:1],
    )
    cita = replace(ATO_1020, id="cita", documentos=ATO_1020.documentos[:1])
    _gravar(tmp_path, alvo, {"1": "**Art. 1º** Disposição."})
    _gravar(tmp_path, cita, {cita.documentos[0].id: f"Conforme a {consulta}."})
    indexar(tmp_path, [cita, alvo])
    achados = buscar(tmp_path, consulta)
    assert achados[0].ato_id == "alvo"
    assert "cita" in {r.ato_id for r in achados}
    assert len(achados) == len({(r.ato_id, r.trecho) for r in achados})
    assert not any(
        r.ato_id == "alvo" for r in buscar(tmp_path, consulta, situacao="revogado")
    )
    assert "alvo" not in {r.ato_id for r in buscar(tmp_path, "Portaria 1467")}
