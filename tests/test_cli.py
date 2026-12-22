import io
import sys
from pathlib import Path

import pytest

from falsos import ClienteFalso, resposta_busca_normas
from previc.catalogo import ler_atos
from previc.cli import main


def _catalogar(raiz: Path, cliente: ClienteFalso) -> int:
    argumentos = ["--raiz", str(raiz), "catalogar", "--origem", "busca-normas"]
    return main(argumentos, cliente=cliente)


def test_catalogar_grava_e_informa_mudancas(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cliente = ClienteFalso(busca_normas=resposta_busca_normas())
    assert _catalogar(tmp_path, cliente) == 0
    assert len(ler_atos(tmp_path / "catalogo" / "atos.jsonl")) == 7
    assert "7 incluídos" in capsys.readouterr().out
    assert _catalogar(tmp_path, cliente) == 0
    assert "0 incluídos, 0 alterados, 0 ausentes" in capsys.readouterr().out


def test_portal_fora_do_ar_preserva_catalogo(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _catalogar(tmp_path, ClienteFalso(busca_normas=resposta_busca_normas()))
    antes = (tmp_path / "catalogo" / "atos.jsonl").read_bytes()
    assert _catalogar(tmp_path, ClienteFalso()) == 2
    assert (tmp_path / "catalogo" / "atos.jsonl").read_bytes() == antes
    assert "sem resposta" in capsys.readouterr().err


def test_sem_comando_mostra_ajuda_e_nao_acessa_rede(
    capsys: pytest.CaptureFixture[str],
) -> None:
    cliente = ClienteFalso()
    assert main([], cliente=cliente) == 0
    assert "catalogar" in capsys.readouterr().out
    assert cliente.pedidos == []


def test_saida_em_cp1252_nao_falha(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saida = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(saida, "cp1252"))
    cliente = ClienteFalso(busca_normas=resposta_busca_normas())
    assert _catalogar(tmp_path / "ação→", cliente) == 0
    sys.stdout.flush()
    assert "incluídos" in saida.getvalue().decode("utf-8")
