"""CLI do subsistema de periódicos — python -m tools journals <subcomando>."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DATA_DIR, DB_PATH, NOTA_REVISTAS, RAW_DIR, garantir_dirs
from . import db as jdb


def main(argv: list[str] | None = None) -> int:
    from .remoto import encaminhar, precisa_encaminhar

    if precisa_encaminhar():
        return encaminhar(list(sys.argv[1:] if argv is None else argv))
    parser = argparse.ArgumentParser(
        prog="python -m tools journals",
        description="Radar Qualis — recomenda periódicos para submissão (Área 22)",
    )
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("init-db", help="Criar o banco data/journals/periodicos.db")

    p_dq = sub.add_parser(
        "download-qualis",
        help="Baixar o XLSX oficial do Qualis 2021-2024 do Sucupira",
    )
    p_dq.add_argument(
        "--destino", default=str(RAW_DIR / "qualis_2021_2024.xlsx")
    )

    p_iq = sub.add_parser(
        "ingest-qualis", help="Ingerir planilha Qualis (XLSX/CSV) em qualis_raw"
    )
    p_iq.add_argument("--arquivo", required=True)

    p_is = sub.add_parser(
        "ingest-scimago", help="Ingerir CSV do Scimago (SJR) em scimago_raw"
    )
    p_is.add_argument("--csv", required=True)
    p_is.add_argument("--ano", type=int, help="Ano, se o CSV não tiver coluna year")

    p_ic = sub.add_parser(
        "ingest-scimago-categorias",
        help="Ingerir categorias Scopus por quartil (base da Porta A, Área 22)",
    )
    p_ic.add_argument("--csv", required=True,
                      help="CSV: issn,categoria,quartil,ano")

    p_isp = sub.add_parser(
        "ingest-scielo-sp",
        help="Ingerir a coleção SciELO Saúde Pública (Porta B, Área 22)",
    )
    p_isp.add_argument(
        "--arquivo",
        default=str(RAW_DIR / "scielo_saude_publica.json"),
        help="JSON da coleção (articlemeta)",
    )

    p_seed = sub.add_parser(
        "seed-from-vault", help="Semear base com a lista curada da Wiki"
    )
    p_seed.add_argument("--arquivo", default=str(NOTA_REVISTAS))
    p_seed.add_argument("--origem", default="nota-ia-saude")
    p_seed.add_argument(
        "--sem-resolver", action="store_true",
        help="Só parsear, sem resolver ISSN online",
    )

    p_enrich = sub.add_parser(
        "enrich", help="Enriquecer periódicos via APIs abertas (cache-first)"
    )
    p_enrich.add_argument("--issn", action="append", default=[],
                          help="ISSN específico (repetível)")
    p_enrich.add_argument("--all", action="store_true",
                          help="Todos os periódicos da base")
    p_enrich.add_argument("--stale-only", action="store_true",
                          help="Só campos com TTL vencido (default: idem)")
    p_enrich.add_argument("--refresh", action="store_true",
                          help="Forçar re-consulta mesmo com cache fresco")

    p_rec = sub.add_parser(
        "recommend", help="Gerar finalistas para um tema ou manuscrito"
    )
    p_rec.add_argument("--tema", help="Tema/abstract em texto livre")
    p_rec.add_argument("--perfil", help="JSON de perfil estruturado (do LLM)")
    p_rec.add_argument("--manuscrito", help="Arquivo .md do manuscrito")
    p_rec.add_argument("--top", type=int, default=12)
    p_rec.add_argument("--output", "-o", help="JSON de saída (finalistas)")
    p_rec.add_argument("--todas-as-areas", action="store_true",
                       help="Não filtrar pelas áreas de interesse (pesos.yaml)")
    p_rec.add_argument("--sem-descoberta", action="store_true",
                       help="Não buscar candidatos novos no OpenAlex (só base local)")

    p_rep = sub.add_parser(
        "report", help="Gerar relatório Markdown a partir de finalistas JSON"
    )
    p_rep.add_argument("--finalistas", required=True)
    p_rep.add_argument("--julgamento", help="JSON com julgamento do modelo forte")
    p_rep.add_argument("--output", "-o", required=True)

    p_snap = sub.add_parser(
        "snapshot", help="Capturar páginas de editora (texto) para extração LLM"
    )
    p_snap.add_argument("--issn", action="append", default=[])
    p_snap.add_argument("--finalistas", help="JSON de finalistas (captura em lote)")

    p_imp = sub.add_parser(
        "import-extraction",
        help="Validar e gravar extrações LLM (anti-alucinação por substring)",
    )
    p_imp.add_argument("--arquivo", required=True,
                       help="JSON com extrações dos subagentes")

    p_isc = sub.add_parser(
        "ingest-scopus",
        help="Ingerir a lista pública de fontes da Scopus (indexação e categorias)",
    )
    p_isc.add_argument("--xlsx", required=True,
                       help="ext_list_<mês>_<ano>.xlsx baixado de elsevier.com")

    p_dsc = sub.add_parser(
        "download-scielo", help="Baixar a lista de uma coleção SciELO (articlemeta)"
    )
    p_dsc.add_argument("--colecao", default="scl", help="scl = SciELO Brasil")
    p_dsc.add_argument("--destino", default=str(RAW_DIR / "scielo_brasil.json"))

    p_isco = sub.add_parser(
        "ingest-scielo-colecao", help="Ingerir o JSON de uma coleção SciELO"
    )
    p_isco.add_argument("--colecao", default="scl")
    p_isco.add_argument("--arquivo", default=str(RAW_DIR / "scielo_brasil.json"))

    p_ch5 = sub.add_parser(
        "capturar-h5",
        help="Capturar o h5 do Google Scholar Metrics (lista por idioma) em CSV",
    )
    p_ch5.add_argument("--idioma", default="pt", help="pt ou es")
    p_ch5.add_argument("--output", "-o", required=True, help="CSV de saída")

    p_ih5 = sub.add_parser("ingest-h5", help="Ingerir um CSV de h5 já revisado")
    p_ih5.add_argument("--csv", required=True)

    p_po = sub.add_parser(
        "registrar-percentil",
        help="Registrar percentil oficial (CiteScore ou JIF) lido em página oficial",
    )
    p_po.add_argument("--issn", required=True)
    p_po.add_argument("--base", required=True, choices=["scopus", "wos"])
    p_po.add_argument("--categoria", required=True)
    p_po.add_argument("--percentil", required=True, type=float)
    p_po.add_argument("--ano", type=int)
    p_po.add_argument("--fonte", required=True, help="URL e trecho lido")

    p_ck = sub.add_parser(
        "checar",
        help="Status de consolidação de qualquer periódico, por nome ou ISSN (sem rede)",
    )
    p_ck.add_argument("consulta", nargs="+", help="Nome (ou parte) ou ISSN")
    p_ck.add_argument("--limite", type=int, default=8)
    p_ck.add_argument("--json", action="store_true", help="Saída em JSON")

    p_ix = sub.add_parser(
        "exportar-indice",
        help="Gravar o veredito de todos os periódicos conhecidos (busca do site)",
    )
    p_ix.add_argument("--output", "-o", default=str(DB_PATH.parent / "indice_checagem.json"))

    sub.add_parser(
        "recalcular",
        help="Reaplicar as regras de consolidação a toda a base (sem rede)",
    )

    p_pn = sub.add_parser(
        "painel",
        help="Tabela da base com as duas réguas: consolidação e Qualis 2021-2024",
    )
    p_pn.add_argument("--output", "-o", help="Arquivo Markdown (default: tela)")
    p_pn.add_argument("--json", help="Também gravar os dados em JSON")
    p_pn.add_argument("--todas-as-areas", action="store_true",
                      help="Incluir revistas fora das áreas de interesse")

    p_fu = sub.add_parser(
        "fundir", help="Fundir outro banco neste, campo a campo, sem perder dado"
    )
    p_fu.add_argument("--de", required=True, help="Banco a fundir (só leitura)")
    p_fu.add_argument("--auditoria", required=True, help="CSV com cada decisão")

    p_ro = sub.add_parser(
        "rotina",
        help="Rotina agendada: Scimago novo, dados vencidos e recálculo (15/01 e 15/07)",
    )
    p_ro.add_argument("--sem-rede", action="store_true", help="Só recalcular")

    p_cs = sub.add_parser(
        "buscar-citescore",
        help="CiteScore e percentis por categoria pela API da Elsevier (chave em ~/.config/elsevier/api.env)",
    )
    p_cs.add_argument("--issn", action="append", default=[], help="só estes ISSN-L")

    p_fx = sub.add_parser("faxina", help="Correções de dados conhecidas (idempotente)")
    p_fx.add_argument("--ver", action="store_true", help="Só mostrar, sem gravar")

    p_am = sub.add_parser(
        "ampliar",
        help="Carregar as revistas do Qualis 2021-2024 de uma área (padrão: Saúde Coletiva, A1 a B1)",
    )
    p_am.add_argument("--estratos", default="A1,A2,A3,A4,B1")
    p_am.add_argument("--area", default="SAÚDE COLETIVA")
    p_am.add_argument("--auditoria", help="CSV com a decisão de cada revista")
    p_am.add_argument("--paralelo", type=int, default=6)
    p_am.add_argument("--limite", type=int)

    p_in = sub.add_parser(
        "instrucoes",
        help="Ler a página de instruções aos autores (taxa, prazo, tipos de artigo)",
    )
    p_in.add_argument("--issn", action="append", default=[])
    p_in.add_argument("--todas-as-areas", action="store_true")
    p_in.add_argument("--refazer", action="store_true", help="Reler as já tentadas")
    p_in.add_argument("--refazer-nao-lidas", action="store_true",
                      help="Tentar de novo as não lidas (menos SAGE e Taylor & Francis)")
    p_in.add_argument("--paralelo", type=int, default=16)
    p_in.add_argument("--trechos", help="Pasta onde gravar os trechos para a extração")

    p_mq = sub.add_parser(
        "melhor-qualis",
        help='Consulta "melhor Qualis que aceita este tipo de artigo"',
    )
    p_mq.add_argument("--tipo", required=True,
                      help="original, revisao, revisao-sistematica, relato-de-experiencia, "
                           "relato-de-caso, comunicacao-breve, ensaio-debate, protocolo, "
                           "metodologico, carta, resenha")
    p_mq.add_argument("--palavras", help="Palavras-chave em inglês, separadas por vírgula")
    p_mq.add_argument("--so-consolidadas", action="store_true")
    p_mq.add_argument("--estrato-minimo", default="B1")
    p_mq.add_argument("--todas-as-areas", action="store_true")
    p_mq.add_argument("--top", type=int, default=25)
    p_mq.add_argument("--output", "-o", help="Markdown de saída")
    p_mq.add_argument("--json", help="JSON de saída")

    sub.add_parser("status", help="Estado da base (contagens, registros vencidos)")

    p_exp = sub.add_parser(
        "export-nota", help="Gerar atualização da Nota de Revistas (preview)"
    )
    p_exp.add_argument("--output", "-o",
                       help="Arquivo de saída (default: stdout/preview)")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 1

    try:
        return _dispatch(args)
    except Exception as e:
        print(f"\nERRO: {e}", file=sys.stderr)
        return 1


def _dispatch(args) -> int:
    if args.command == "init-db":
        garantir_dirs()
        conn = jdb.connect()
        jdb.init_db(conn)
        print(f"Banco inicializado: {DB_PATH}")
        return 0

    if args.command == "download-qualis":
        from .qualis import baixar_qualis

        destino = Path(args.destino)
        print("Baixando XLSX oficial do Sucupira (pode levar minutos)...")
        baixar_qualis(destino)
        print(f"Salvo em: {destino} ({destino.stat().st_size:,} bytes)")
        print("Próximo passo: ingest-qualis --arquivo", destino)
        return 0

    if args.command == "ingest-qualis":
        from .qualis import ingerir_qualis

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_qualis(conn, Path(args.arquivo))
        print(
            f"Qualis ingerido: {stats['issns']:,} ISSNs "
            f"({stats['invalidos']} linhas inválidas, "
            f"{stats['conflitos_estrato']} conflitos de estrato)"
        )
        return 0

    if args.command == "ingest-scimago":
        from .scimago import ingerir_scimago

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_scimago(conn, Path(args.csv), ano=args.ano)
        print(
            f"Scimago ingerido: {stats['gravados']:,} registros "
            f"({stats['issns_invalidos']} ISSNs inválidos)"
        )
        return 0

    if args.command == "ingest-scimago-categorias":
        from .scimago import ingerir_categorias

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_categorias(conn, Path(args.csv))
        print(
            f"Categorias Scimago: {stats['linhas']:,} linhas, "
            f"{stats['issns']:,} ISSNs ({stats['invalidos']} inválidas)"
        )
        return 0

    if args.command == "ingest-scielo-sp":
        from .scielo import ingerir_scielo_sp

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_scielo_sp(conn, Path(args.arquivo))
        print(
            f"SciELO Saúde Pública: {stats['periodicos']} periódicos "
            f"({stats['issns']} ISSNs)"
        )
        return 0

    if args.command == "ingest-scopus":
        from .scopus import ingerir_fontes

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_fontes(conn, Path(args.xlsx))
        print(
            f"Scopus: {stats['fontes']:,} fontes, {stats['issns']:,} ISSNs, "
            f"{stats['categorias_asjc']} categorias ASJC"
        )
        return 0

    if args.command == "download-scielo":
        from .scielo import baixar_colecao

        stats = baixar_colecao(args.colecao, Path(args.destino))
        print(f"Coleção {stats['colecao']}: {stats['periodicos']} periódicos em {args.destino}")
        return 0

    if args.command == "ingest-scielo-colecao":
        from .scielo import ingerir_colecao

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_colecao(conn, Path(args.arquivo), args.colecao)
        print(f"SciELO {args.colecao}: {stats['periodicos']} periódicos ({stats['issns']} ISSNs)")
        return 0

    if args.command == "capturar-h5":
        from .h5 import capturar_lista, resolver_issns, salvar_csv

        conn = jdb.connect()
        jdb.init_db(conn)
        itens = resolver_issns(conn, capturar_lista(args.idioma))
        salvar_csv(itens, Path(args.output))
        sem = [i["titulo"] for i in itens if not i["issn"]]
        print(f"h5: {len(itens)} títulos em {args.output}; {len(sem)} sem ISSN (revisar à mão)")
        return 0

    if args.command == "ingest-h5":
        from .h5 import ingerir_h5

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = ingerir_h5(conn, Path(args.csv))
        print(f"h5: {stats['gravados']} gravados de {stats['linhas']} linhas ({stats['sem_issn']} sem ISSN)")
        return 0

    if args.command == "buscar-citescore":
        from .citescore import buscar_todos
        from .consolidacao import recalcular_todos

        conn = jdb.connect()
        jdb.init_db(conn)
        cont = buscar_todos(conn, args.issn or None)
        print(f"CiteScore: {cont}")
        print(f"Recalculado: {recalcular_todos(conn)}")
        return 0

    if args.command == "registrar-percentil":
        conn = jdb.connect()
        jdb.init_db(conn)
        issn = jdb.normalizar_issn(args.issn)
        if not issn:
            print(f"ISSN inválido: {args.issn}", file=sys.stderr)
            return 1
        conn.execute(
            "INSERT OR REPLACE INTO percentis_oficiais (issn, base, categoria, "
            "percentil, ano, fonte, verificado_em) VALUES (?,?,?,?,?,?,?)",
            (issn, args.base, args.categoria, args.percentil, args.ano,
             args.fonte, jdb.hoje_iso()),
        )
        conn.commit()
        print(f"Percentil oficial registrado: {issn} {args.categoria} {args.percentil:g}")
        return 0

    if args.command == "checar":
        import json as _json

        from .checar import checar, texto_checagem

        conn = jdb.connect()
        jdb.init_db(conn)
        consulta = " ".join(args.consulta)
        resultados = checar(conn, consulta, args.limite)
        if args.json:
            print(_json.dumps(resultados, ensure_ascii=False, indent=1))
        else:
            print(texto_checagem(consulta, resultados))
        return 0

    if args.command == "exportar-indice":
        from .checar import exportar_indice

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = exportar_indice(conn, Path(args.output))
        print(f"Índice: {stats['periodicos']:,} periódicos, {stats['bytes']:,} bytes em {args.output}")
        return 0

    if args.command == "recalcular":
        from .consolidacao import REGRAS_VERSAO, recalcular_todos

        conn = jdb.connect()
        jdb.init_db(conn)
        contagem = recalcular_todos(conn)
        print(f"Regras: {REGRAS_VERSAO}")
        for k in ("consolidado", "incerto", "nao_consolidado"):
            print(f"  {k}: {contagem.get(k, 0)}")
        from .interesse import aplicar_todos

        area = aplicar_todos(conn)
        print(f"Áreas de interesse: {area['dentro']} dentro, {area['fora']} fora")
        from .checar import exportar_indice

        stats = exportar_indice(conn, DB_PATH.parent / "indice_checagem.json")
        print(f"Índice da checagem: {stats['periodicos']:,} periódicos "
              f"({stats['bytes']:,} bytes em data/journals/indice_checagem.json)")
        return 0

    if args.command == "painel":
        from .painel import gerar_painel

        conn = jdb.connect()
        jdb.init_db(conn)
        return gerar_painel(
            conn,
            output=Path(args.output) if args.output else None,
            json_path=Path(args.json) if args.json else None,
            todas_as_areas=args.todas_as_areas,
        )

    if args.command == "seed-from-vault":
        from .seed_vault import semear

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = semear(
            conn, Path(args.arquivo), args.origem,
            resolver=not args.sem_resolver,
        )
        print(
            f"\nSemeadura: {stats['resolvidos']}/{stats['entradas']} resolvidos."
        )
        if stats["pendentes"]:
            print("Pendentes (resolver manualmente):")
            for t in stats["pendentes"]:
                print(f"  - {t}")
        return 0

    if args.command == "enrich":
        from .enrich import enriquecer

        conn = jdb.connect()
        jdb.init_db(conn)
        return enriquecer(
            conn, issns=args.issn, todos=args.all, refresh=args.refresh
        )

    if args.command == "faxina":
        from .faxina import rodar as faxinar

        conn = jdb.connect()
        jdb.init_db(conn)
        mud = faxinar(conn, aplicar=not args.ver)
        print("| Onde | Item | Antes | Depois | Motivo |\n|---|---|---|---|---|")
        for m in mud:
            print(f"| {m['onde']} | {m['item']} | {m['antes']} | {m['depois']} | {m['motivo']} |")
        print(f"{len(mud)} itens" + (" (nada gravado)" if args.ver else ""))
        return 0

    if args.command == "rotina":
        from datetime import datetime

        from .rotina import rodar

        conn = jdb.connect()
        jdb.init_db(conn)
        res = rodar(conn, sem_rede=args.sem_rede)
        print(f"{datetime.now():%Y-%m-%d %H:%M} ROTINA-RADAR-QUALIS: ok "
              + "; ".join(f"{k}={v}" for k, v in res.items()))
        return 0

    if args.command == "ampliar":
        from .ampliar import ampliar
        r = ampliar(DB_PATH, tuple(args.estratos.split(",")), args.area.upper(),
                    Path(args.auditoria) if args.auditoria else None,
                    args.paralelo, args.limite)
        print(json.dumps(r, ensure_ascii=False))
        return 0

    if args.command == "instrucoes":
        from .instrucoes import localizar_e_capturar, montar_trechos
        res = localizar_e_capturar(DB_PATH, args.issn or None,
                                   so_interesse=not args.todas_as_areas,
                                   paralelo=args.paralelo, refazer=args.refazer,
                                   refazer_nao_lidas=args.refazer_nao_lidas)
        from collections import Counter
        cont = Counter(r["status"].split(" (")[0] for r in res)
        for k, v in cont.most_common():
            print(f"  {v:4d}  {k}")
        if args.trechos:
            n = montar_trechos(DB_PATH, Path(args.trechos))
            print(f"Trechos gravados: {n} revistas em {args.trechos}")
        return 0

    if args.command == "melhor-qualis":
        from .melhor_qualis import consultar, em_markdown
        conn = jdb.connect()
        jdb.init_db(conn)
        r = consultar(conn, args.tipo,
                      [p.strip() for p in args.palavras.split(",")] if args.palavras else None,
                      args.todas_as_areas, args.so_consolidadas, args.estrato_minimo, args.top)
        md = em_markdown(r)
        if args.output:
            Path(args.output).write_text(md, encoding="utf-8")
        if args.json:
            Path(args.json).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        if not args.output:
            print(md)
        return 0

    if args.command == "fundir":
        from .fundir import fundir

        conn = jdb.connect()
        jdb.init_db(conn)
        stats = fundir(conn, Path(args.de), Path(args.auditoria))
        for k, v in stats.items():
            print(f"{k}: {v}")
        print("Rode `recalcular` em seguida.")
        return 0

    if args.command == "recommend":
        from .candidates import recomendar

        conn = jdb.connect()
        jdb.init_db(conn)
        return recomendar(
            conn,
            tema=args.tema,
            perfil_path=args.perfil,
            manuscrito=args.manuscrito,
            top=args.top,
            output=args.output,
            descoberta=not args.sem_descoberta,
            todas_as_areas=args.todas_as_areas,
        )

    if args.command == "report":
        from .report import gerar_relatorio

        return gerar_relatorio(
            finalistas_path=Path(args.finalistas),
            julgamento_path=Path(args.julgamento) if args.julgamento else None,
            output=Path(args.output),
        )

    if args.command == "snapshot":
        from .snapshot import capturar

        conn = jdb.connect()
        jdb.init_db(conn)
        return capturar(conn, issns=args.issn, finalistas_path=args.finalistas)

    if args.command == "import-extraction":
        from .import_extraction import importar

        conn = jdb.connect()
        jdb.init_db(conn)
        return importar(conn, Path(args.arquivo))

    if args.command == "status":
        return _cmd_status()

    if args.command == "export-nota":
        from .export_nota import exportar_nota

        conn = jdb.connect()
        return exportar_nota(conn, output=Path(args.output) if args.output else None)

    return 1


def _cmd_status() -> int:
    from .config import (TTL_DOAJ, TTL_MEDLINE, TTL_METRICAS)

    if not DB_PATH.exists():
        print(f"Banco inexistente ({DB_PATH}). Rode: init-db")
        return 1
    conn = jdb.connect()
    jdb.init_db(conn)

    def contar(sql):
        return conn.execute(sql).fetchone()[0]

    print(f"Base: {DB_PATH}")
    print(f"  periodicos:            {contar('SELECT COUNT(*) FROM periodicos'):,}")
    for rotulo, valor in (("consolidadas", "consolidado"), ("incertas", "incerto"),
                          ("não consolidadas", "nao_consolidado")):
        n = conn.execute(
            "SELECT COUNT(*) FROM periodicos WHERE veredito = ?", (valor,)
        ).fetchone()[0]
        print(f"    {rotulo + ':':<22}{n}")
    print(f"    das suas áreas:       "
          f"{contar('SELECT COUNT(*) FROM periodicos WHERE area_interesse = 1')}")
    print(f"  scopus_fontes:         {contar('SELECT COUNT(*) FROM scopus_fontes'):,} ISSNs")
    print(f"  scielo_colecoes:       {contar('SELECT COUNT(*) FROM scielo_colecoes'):,} ISSNs")
    print(f"  h5_google:             {contar('SELECT COUNT(*) FROM h5_google')} ISSNs")
    print(f"  percentis_oficiais:    {contar('SELECT COUNT(*) FROM percentis_oficiais')}")
    print(f"  qualis_raw (legado):   {contar('SELECT COUNT(*) FROM qualis_raw'):,}")
    print(f"  scimago_categorias:    {contar('SELECT COUNT(*) FROM scimago_categorias'):,} "
          f"linhas ({contar('SELECT COUNT(DISTINCT issn) FROM scimago_categorias'):,} ISSNs)")
    print(f"  scielo_sp (Porta B):   {contar('SELECT COUNT(*) FROM scielo_sp')} ISSNs")
    print(f"  scimago_raw (SJR):     {contar('SELECT COUNT(*) FROM scimago_raw'):,}")
    print(f"  curados:               {contar('SELECT COUNT(*) FROM curados')} "
          f"({contar('SELECT COUNT(*) FROM curados WHERE issn_l IS NULL')} pendentes)")
    print(f"  snapshots:             {contar('SELECT COUNT(*) FROM snapshots')}")

    vencidos = {
        f"DOAJ/APC (>{TTL_DOAJ}d)": (
            "SELECT COUNT(*) FROM periodicos WHERE doaj_verificado_em IS NULL "
            f"OR date(doaj_verificado_em) < date('now', '-{TTL_DOAJ} days')"
        ),
        f"métricas (>{TTL_METRICAS}d)": (
            "SELECT COUNT(*) FROM periodicos WHERE metricas_verificado_em IS NULL "
            f"OR date(metricas_verificado_em) < date('now', '-{TTL_METRICAS} days')"
        ),
        f"MEDLINE (>{TTL_MEDLINE}d)": (
            "SELECT COUNT(*) FROM periodicos WHERE medline_verificado_em IS NULL "
            f"OR date(medline_verificado_em) < date('now', '-{TTL_MEDLINE} days')"
        ),
    }
    print("  Registros com verificação vencida:")
    for nome, sql in vencidos.items():
        print(f"    {nome}: {contar(sql)}")
    return 0
