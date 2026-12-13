"""Paths e TTLs do subsistema de periódicos."""

from __future__ import annotations

import os
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent  # tools/
REPO_DIR = TOOLS_DIR.parent                          # ~/bin/escrita-tooling

DATA_DIR = REPO_DIR / "data" / "journals"
# Um banco só (desde 13/12/2026): o da VPS, que o site radar.sus.wiki.br lê.
# Em outra máquina o comando se encaminha sozinho para a VPS (cli.py).
# RADAR_QUALIS_DB aponta para outro arquivo (testes, cópia de trabalho).
DB_PATH = Path(os.environ.get("RADAR_QUALIS_DB") or DATA_DIR / "periodicos.db")
HOST_DO_BANCO = "sus"            # hostname da VPS
SSH_DO_BANCO = "hostinger"       # alias ssh da VPS nas outras máquinas
REPO_NA_VPS = "~/bin/escrita-tooling"
RELATORIOS_DIR = DATA_DIR / "relatorios"   # o site lista cada recomendação daqui
RAW_DIR = DATA_DIR / "raw"            # planilhas baixadas (Qualis, SJR)
SNAPSHOTS_DIR = DATA_DIR / "snapshots"  # texto de páginas de editora
EXPORT_CSV = DATA_DIR / "periodicos_export.csv"

# Nota curada na Wiki (dados-semente e destino do export)
# Desde 13/12/2026 aponta para o Memex (a página saiu de Notas/ do Cockpit);
# o comando roda na VPS, onde a Wiki está.
NOTA_REVISTAS = (
    Path.home() / "Wiki" / "Memex" / "Revistas para publicação — IA em saúde.md"
)

# TTL em dias por família de campo. Qualis não tem TTL: o 2021-2024 é o
# último Qualis de periódicos (CAPES descontinuou a classificação).
TTL_METRICAS = 365   # OpenAlex summary_stats
TTL_DOAJ = 180       # APC, licença, peer review
TTL_MEDLINE = 365    # NLM Catalog
TTL_SNAPSHOT = 180   # páginas de editora (tempo de decisão, taxa, tipos)


def garantir_dirs() -> None:
    """Cria a árvore data/journals/ (gitignored) se não existir."""
    for d in (DATA_DIR, RAW_DIR, SNAPSHOTS_DIR):
        d.mkdir(parents=True, exist_ok=True)
