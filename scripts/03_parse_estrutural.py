import json
import re
from pathlib import Path

IN_PATH = Path("data/02_split/emendas_raw.jsonl")
PARSED_DIR = Path("data/03_parsed")
OUT_PATH = PARSED_DIR / "emendas_estruturadas.json"
ERRORS_PATH = PARSED_DIR / "erros_parse.json"

ROW_ORCAMENTO_RE = re.compile(
    r"(?P<uo>\d{4,6})\s+"
    r"(?P<pt>\d{2}\.\d{3}\.\d{4}\.\d{4})\s+"
    r"(?P<natureza>\d\.\d\.\d{2}\.\d{2}(?:\.\d{2})?)\s+"
    r"(?P<fonte>\d{3,4})\s+"
    r"(?:(?P<esfera>[FSIO])\s+)?"
    r"(?P<valor>\d{1,3}(?:\.\d{3})*,\d{2})"
)


def norm_espacos(texto: str | None) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto).strip()


def valor_br_para_float(valor_str: str) -> float:
    return float(valor_str.replace(".", "").replace(",", "."))


def extrair_campo(padrao: str, texto: str, flags: int = re.IGNORECASE) -> str:
    m = re.search(padrao, texto, flags)
    return norm_espacos(m.group(1)) if m else ""


def extrair_linhas_orcamento(bloco: str) -> list[dict]:
    linhas = []
    for m in ROW_ORCAMENTO_RE.finditer(bloco):
        d = m.groupdict()
        d["valor_num"] = valor_br_para_float(d["valor"])
        linhas.append(d)
    return linhas


def parse_emenda(item: dict) -> tuple[dict, list[str]]:
    txt = item["texto_bruto"]
    erros = []

    protocolo = extrair_campo(r"Protocolo:\s*(\d+)", txt)
    numero = extrair_campo(r"N[úu]mero:\s*(\d+)", txt)
    data = extrair_campo(r"Data:\s*(\d{2}/\d{2}/\d{4})", txt)
    hora = extrair_campo(r"Hora:\s*(\d{2}:\d{2})", txt)

    # Recorta tabelas de Projeto Deduzido e Projeto Beneficiado
    bloco_ded = extrair_campo(
        r"PROJETO DEDUZIDO\s*(.*?)\s*PROJETO BENEFICIADO", txt, re.IGNORECASE | re.DOTALL
    )
    bloco_ben = extrair_campo(
        r"PROJETO BENEFICIADO\s*(.*?)(?=PROGRAMA\s+\d{3,4}|A[ÇC][ÃA]O\s+\d{3,4}|TEXTO DA EMENDA:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )

    deduzidos = extrair_linhas_orcamento(bloco_ded)
    beneficiados = extrair_linhas_orcamento(bloco_ben)

    if not deduzidos:
        erros.append("sem_linha_projeto_deduzido")
    if not beneficiados:
        erros.append("sem_linha_projeto_beneficiado")

    # Programa e Ação beneficiados
    m_prog = re.search(
        r"PROGRAMA\s+(\d{3,4})\s*-\s*(.+?)(?=\n\s*A[ÇC][ÃA]O\s+\d{3,4}|\n\s*TEXTO DA EMENDA:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    programa_ben_num = m_prog.group(1).strip() if m_prog else ""
    programa_ben_nome = norm_espacos(m_prog.group(2)) if m_prog else ""

    m_acao = re.search(
        r"A[ÇC][ÃA]O\s+(\d{3,4})\s*-\s*(.+?)(?=\n\s*TEXTO DA EMENDA:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    acao = f"{m_acao.group(1).strip()} - {norm_espacos(m_acao.group(2))}" if m_acao else ""

    texto_emenda = extrair_campo(
        r"TEXTO DA EMENDA:\s*(.+?)(?=\n\s*Justificativa:|\n\s*Entidade Beneficiada:|\n\s*Micro-regi[ãa]o:|\n\s*Autor:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    justificativa = extrair_campo(
        r"Justificativa:\s*(.+?)(?=\n\s*Entidade Beneficiada:|\n\s*Micro-regi[ãa]o:|\n\s*Munic[íi]pio:|\n\s*Autor:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )

    entidade_bruta = extrair_campo(
        r"Entidade Beneficiada:\s*(.+?)(?=\n\s*Micro-regi[ãa]o:|\n\s*Munic[íi]pio:|\n\s*Autor:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    cnpj = ""
    instituicao = entidade_bruta
    m_cnpj = re.match(r"^(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})\s*-\s*(.+)$", entidade_bruta)
    if m_cnpj:
        cnpj = m_cnpj.group(1)
        instituicao = norm_espacos(m_cnpj.group(2))

    # Micro-região e Município
    microrregiao = ""
    municipio = ""
    m_loc = re.search(
        r"Micro-regi[ãa]o:\s*(.+?)\s+Munic[íi]pio:\s*(.+?)(?=\n|$)", txt, re.IGNORECASE
    )
    if m_loc:
        microrregiao = norm_espacos(m_loc.group(1))
        municipio = norm_espacos(m_loc.group(2))
    else:
        municipio = extrair_campo(r"Munic[íi]pio:\s*(.+?)(?=\n|$)", txt)

    # Autor e Partido
    deputado = ""
    partido = ""
    m_aut = re.search(r"Autor:\s*(.+?)\s+Partido:\s*(.+?)(?=\n|$)", txt, re.IGNORECASE)
    if m_aut:
        deputado = norm_espacos(m_aut.group(1))
        partido = norm_espacos(m_aut.group(2))
    else:
        deputado = extrair_campo(r"Autor:\s*(.+?)(?=\n|$)", txt)
        partido = extrair_campo(r"Partido:\s*(.+?)(?=\n|$)", txt)

    if not numero:
        erros.append("sem_numero_emenda")
    if not deputado:
        erros.append("sem_deputado")

    valor_total = round(sum(r["valor_num"] for r in beneficiados), 2) if beneficiados else (
        round(sum(r["valor_num"] for r in deduzidos), 2) if deduzidos else 0.0
    )

    registro = {
        "indice_bloco": item["indice_bloco"],
        "pagina_inicial": item["pagina_inicial"],
        "protocolo": protocolo,
        "numero_emenda": numero,
        "data": data,
        "hora": hora,
        "valor": valor_total,
        "acao": acao,
        "texto_emenda": texto_emenda,
        "justificativa": justificativa,
        "deputado": deputado,
        "partido": partido,
        "microrregiao": microrregiao,
        "municipio": municipio,
        "cnpj": cnpj,
        "instituicao": instituicao,
        "fonte_numero": " | ".join(dict.fromkeys(r["fonte"] for r in beneficiados)) or " | ".join(
            dict.fromkeys(r["fonte"] for r in deduzidos)
        ),
        "programa_beneficiado_numero": programa_ben_num,
        "programa_beneficiado_nome": programa_ben_nome,
        "pt_beneficiado_numero": " | ".join(dict.fromkeys(r["pt"] for r in beneficiados)),
        "uo_beneficiada": " | ".join(dict.fromkeys(r["uo"] for r in beneficiados)),
        "natureza_beneficiada_numero": " | ".join(dict.fromkeys(r["natureza"] for r in beneficiados)),
        "pt_deduzido_numero": " | ".join(dict.fromkeys(r["pt"] for r in deduzidos)),
        "uo_deduzida": " | ".join(dict.fromkeys(r["uo"] for r in deduzidos)),
        "natureza_deduzida_numero": " | ".join(dict.fromkeys(r["natureza"] for r in deduzidos)),
        "multiplos_deduzidos": len(deduzidos) > 1,
        "multiplos_beneficiados": len(beneficiados) > 1,
        "texto_possivelmente_truncado": bool(re.search(r"&[a-z]{1,6}$", texto_emenda, re.IGNORECASE)),
    }
    return registro, erros


def main() -> None:
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    registros = []
    erros_lista = []

    with IN_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            item = json.loads(line)
            reg, errs = parse_emenda(item)
            registros.append(reg)
            if errs:
                erros_lista.append(
                    {
                        "indice_bloco": item["indice_bloco"],
                        "numero_emenda": reg["numero_emenda"],
                        "pagina_inicial": item["pagina_inicial"],
                        "erros": errs,
                        "amostra": item["texto_bruto"][:400],
                    }
                )

    OUT_PATH.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")
    ERRORS_PATH.write_text(json.dumps(erros_lista, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 3] Concluído: {len(registros)} emendas estruturadas | {len(erros_lista)} com alertas")


if __name__ == "__main__":
    main()
