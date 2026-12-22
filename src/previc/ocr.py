"""Leitura de páginas digitalizadas com o Tesseract."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

_LIMITE_SEGUNDOS = 120
_INCISO = re.compile(r"^[IVXl|]{1,6}(?=\s*[-–—]\s)", re.MULTILINE)
_PARAGRAFO = re.compile(r"^[8$]\s?(\d{1,2})\s?[º°o](?=\s)", re.MULTILINE)


class ErroOcr(RuntimeError):
    """O Tesseract não conseguiu ler a página."""


def corrigir(texto: str) -> str:
    """Corrige trocas previsíveis no início de incisos e parágrafos."""
    texto = _INCISO.sub(lambda m: re.sub(r"[l|]", "I", m[0]), texto)
    return _PARAGRAFO.sub(r"§ \1º", texto)


@dataclass(frozen=True)
class Ocr:
    """Tesseract em português."""

    executavel: Path
    tessdata: Path | None = None

    def pagina(self, imagem_png: bytes) -> str:
        """Texto da página, com linha em branco entre parágrafos."""
        comando = [str(self.executavel), "stdin", "stdout", "-l", "por", "--psm", "3"]
        if self.tessdata:
            comando += ["--tessdata-dir", str(self.tessdata)]
        try:
            saida = subprocess.run(
                comando,
                input=imagem_png,
                capture_output=True,
                timeout=_LIMITE_SEGUNDOS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as erro:
            raise ErroOcr(f"Tesseract: {erro}") from erro
        if saida.returncode:
            motivo = saida.stderr.decode("utf-8", "replace").strip()
            raise ErroOcr(f"Tesseract: {motivo[:200]}")
        return corrigir(saida.stdout.decode("utf-8", "replace"))


def localizar() -> Ocr | None:
    """Tesseract indicado em PREVIC_TESSERACT ou no PATH; None se não houver."""
    indicado = os.environ.get("PREVIC_TESSERACT") or shutil.which("tesseract")
    if not indicado or not Path(indicado).is_file():
        return None
    dados = os.environ.get("PREVIC_TESSDATA")
    return Ocr(Path(indicado), Path(dados) if dados else None)
