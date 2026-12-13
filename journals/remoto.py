"""Encaminha o comando para a VPS, onde mora o banco único (13/12/2026).

Melhoria 5 da revisão de 07/12/2026: um banco só e toda recomendação
gravada no site. Em qualquer máquina que não seja a VPS, `python -m tools
journals ...` copia para lá os arquivos de entrada (perfil, manuscrito,
finalistas, julgamento, planilhas), roda o mesmo comando lá e traz de
volta os arquivos de saída. RADAR_QUALIS_LOCAL=1 ou RADAR_QUALIS_DB
desligam o encaminhamento (testes, cópia de trabalho).
"""

from __future__ import annotations

import os
import shlex
import socket
import subprocess
import sys
import time
from pathlib import Path

from .config import HOST_DO_BANCO, REPO_NA_VPS, SSH_DO_BANCO

ENTRADAS = {"--perfil", "--manuscrito", "--finalistas", "--julgamento",
            "--arquivo", "--csv", "--de"}
SAIDAS = {"--output", "-o", "--json", "--destino", "--auditoria"}


def precisa_encaminhar() -> bool:
    if os.environ.get("RADAR_QUALIS_LOCAL") == "1" or os.environ.get("RADAR_QUALIS_DB"):
        return False
    return socket.gethostname() != HOST_DO_BANCO


def encaminhar(argv: list[str]) -> int:
    pasta = f".cache/radar-qualis-remoto/{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    subprocess.run(["ssh", SSH_DO_BANCO, f"mkdir -p {pasta}"], check=True)
    args = list(argv)
    if args and args[0] == "recommend" and not (SAIDAS & set(a.split("=")[0] for a in args)):
        args += ["-o", "finalistas.json"]
    remotos, trazer = [], []
    i = 0
    while i < len(args):
        a = args[i]
        flag, _, valor = a.partition("=")
        tem_valor_junto = bool(valor)
        if flag in ENTRADAS | SAIDAS:
            if not tem_valor_junto:
                if i + 1 >= len(args):
                    remotos.append(a)
                    break
                valor = args[i + 1]
            local = Path(valor).expanduser()
            remoto = f"{pasta}/{local.name}"
            if flag in ENTRADAS and local.exists():
                subprocess.run(["scp", "-q", str(local), f"{SSH_DO_BANCO}:{remoto}"], check=True)
                valor_novo = f"~/{remoto}"
            elif flag in SAIDAS:
                trazer.append((remoto, local))
                valor_novo = f"~/{remoto}"
            else:
                valor_novo = valor
            remotos += [f"{flag}={valor_novo}"] if tem_valor_junto else [flag, valor_novo]
            i += 1 if tem_valor_junto else 2
            continue
        remotos.append(a)
        i += 1
    cmd = (f"cd {REPO_NA_VPS} && RADAR_QUALIS_LOCAL=1 .venv/bin/python -m tools journals "
           + " ".join(shlex.quote(x) if not x.startswith("~/") else x for x in remotos))
    print(f"[Radar Qualis] o banco único fica na VPS; rodando lá: journals {' '.join(argv)}",
          file=sys.stderr)
    rc = subprocess.run(["ssh", SSH_DO_BANCO, cmd]).returncode
    for remoto, local in trazer:
        local.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["scp", "-q", f"{SSH_DO_BANCO}:{remoto}", str(local)])
    subprocess.run(["ssh", SSH_DO_BANCO, f"rm -rf {pasta}"])
    return rc
