import json
import re
from pathlib import Path

IN_PATH = Path("data/02_split/emendas_raw.jsonl")
PARSED_DIR = Path("data/03_parsed")
OUT_PATH = PARSED_DIR / "emendas_estruturadas.json"
ERRORS_PATH = PARSED_DIR / "erros_parse.json"

# Padrão dos códigos de Projeto Deduzido / Beneficiado (ex.: 80104.04.122.0800.0995, 35101.26.244.0859.Χ.XXX)
PT_CODE_RE = re.compile(r"\b\d{5}\.[0-9XΧ\.]{6,22}\b")
VALOR_RE = re.compile(r"\b\d{1,3}(?:\.\d{3})*,\d{2}\b")
CNPJ_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}[/\.]\d{4}[-/]\d{2}\b")


def norm_espacos(texto: str | None) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto).strip()


def valor_br_para_float(valor_str: str) -> float:
    return float(valor_str.replace(".", "").replace(",", "."))


def extrair_partes_pt(pt_code: str) -> dict:
    """Decompõe códigos como 47901.08.244.0191.2239 em UO, Programa e Ação."""
    if not pt_code:
        return {"uo": "", "programa": "", "acao": ""}
    # Trata casos raros com 3 pontos seguidos (ex.: 80104...0800.0995)
    if "..." in pt_code:
        m = re.match(r"^(\d{5})\.{2,3}(\d{4})\.([0-9XΧ]{4})$", pt_code)
        if m:
            return {"uo": m.group(1), "programa": m.group(2), "acao": m.group(3)}
    partes = pt_code.split(".")
    uo = partes[0] if len(partes) >= 1 else ""
    programa = partes[3] if len(partes) >= 4 else ""
    acao = ".".join(partes[4:]) if len(partes) >= 5 else ""
    return {"uo": uo, "programa": programa, "acao": acao}


def extrair_nome_por_codigo(bloco: str, codigo: str, outro_codigo: str) -> str:
    """
    Extrai a descrição vinculada a um código (UO, Programa ou Ação) dentro de um bloco
    de duas colunas, ignorando o trecho pertencente ao outro código.
    """
    if not bloco or not codigo:
        return ""

    # Remove prefixos de rótulo
    limpo = re.sub(r"^(?:UO's|Programas|A[çc][õo]es)\s*:?\s*", "", bloco, flags=re.IGNORECASE).strip()

    # Localiza "CODIGO - DESCRICAO" até o próximo código de 4 ou 5 dígitos seguido de hífen ou fim
    padrao = re.compile(
        rf"\b{re.escape(codigo)}\s*-\s*(.+?)(?=\b\d{{4,5}}\s*-|\b[XΧ]\.[XΧ]{{3}}\s*-|$)",
        re.IGNORECASE | re.DOTALL,
    )
    m = padrao.search(limpo)
    if not m:
        return ""

    desc = norm_espacos(m.group(1))
    # Evita capturar trechos de outra coluna que começam após " DA SEP" ou " DO ES"
    desc = re.split(r"\s+(?:DA\s+SEP|DO\s+ES)\b", desc, maxsplit=1, flags=re.IGNORECASE)[0]
    # Remove eventuais restos de códigos órfãos no final
    desc = re.sub(r"\s*[-,]\s*$", "", desc).strip()
    return desc


def parse_emenda(item: dict) -> tuple[dict, list[str]]:
    txt = item["texto_bruto"]
    erros = []

    # 1. Cabeçalho numérico (entre início e UO's:)
    cabecalho = txt.split("UO's:")[0] if "UO's:" in txt else txt[:350]
    cabecalho_sem_labels = re.sub(
        r"\b(?:Controle|Protocolo|Projeto\s+Deduzido|Projeto\s+Beneficiado|Valor)\b",
        " ",
        cabecalho,
        flags=re.IGNORECASE,
    )

    m_val = VALOR_RE.search(cabecalho_sem_labels)
    valor_num = valor_br_para_float(m_val.group(0)) if m_val else 0.0
    if not m_val:
        erros.append("sem_valor")

    # Remove o valor e os PTs para isolar Controle / Protocolo e Fonte/Esfera
    sem_val = VALOR_RE.sub(" ", cabecalho_sem_labels)
    pts_encontrados = PT_CODE_RE.findall(sem_val)
    sem_pts = PT_CODE_RE.sub(" ", sem_val)

    # Números inteiros restantes no cabeçalho: os dois primeiros são Controle e Protocolo
    ints_cabecalho = re.findall(r"\b\d{1,5}\b", sem_pts)
    numero_emenda = ints_cabecalho[0].lstrip("0") or ints_cabecalho[0] if ints_cabecalho else ""
    if not numero_emenda:
        erros.append("sem_numero_emenda")

    # 2. Blocos estruturados da tabela: UO's, Programas, Ações, Natureza, Fonte, Esfera
    m_uos = re.search(r"UO's:\s*(.+?)(?=\n\s*Programas\s*:|\n\s*Texto\s*:)", txt, re.IGNORECASE | re.DOTALL)
    bloco_uos = m_uos.group(1) if m_uos else ""

    m_progs = re.search(r"Programas\s*:?\s*(.+?)(?=\n\s*A[çc][õo]es\s*:|\n\s*Texto\s*:)", txt, re.IGNORECASE | re.DOTALL)
    bloco_progs = m_progs.group(1) if m_progs else ""

    m_acoes = re.search(
        r"A[çc][õo]es\s*:?\s*(.+?)(?=\n\s*Natureza\s+de\s+Despesa|\n\s*Fonte\s+de\s+Recurso|\n\s*Texto\s*:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    bloco_acoes = m_acoes.group(1) if m_acoes else ""

    # Identifica qual PT é Deduzido (esquerda em UO's) e qual é Beneficiado (direita em UO's)
    uos_na_linha = re.findall(r"\b(\d{5})\s*-", bloco_uos)
    pt_ded = ""
    pt_ben = ""
    if len(pts_encontrados) >= 2:
        if len(uos_na_linha) >= 2 and pts_encontrados[0].startswith(uos_na_linha[1]):
            pt_ben, pt_ded = pts_encontrados[0], pts_encontrados[1]
        else:
            pt_ded, pt_ben = pts_encontrados[0], pts_encontrados[1]
    elif len(pts_encontrados) == 1:
        pt_ben = pts_encontrados[0]
        erros.append("apenas_um_pt_encontrado")
    else:
        erros.append("sem_codigos_pt")

    partes_ded = extrair_partes_pt(pt_ded)
    partes_ben = extrair_partes_pt(pt_ben)

    uo_ded_nome = extrair_nome_por_codigo(bloco_uos, partes_ded["uo"], partes_ben["uo"])
    uo_ben_nome = extrair_nome_por_codigo(bloco_uos, partes_ben["uo"], partes_ded["uo"])

    prog_ded_nome = extrair_nome_por_codigo(bloco_progs, partes_ded["programa"], partes_ben["programa"])
    prog_ben_nome = extrair_nome_por_codigo(bloco_progs, partes_ben["programa"], partes_ded["programa"])

    acao_ded_nome = extrair_nome_por_codigo(bloco_acoes, partes_ded["acao"], partes_ben["acao"])
    acao_ben_nome = extrair_nome_por_codigo(bloco_acoes, partes_ben["acao"], partes_ded["acao"])

    acao_beneficiada_full = (
        f"{partes_ben['acao']} - {acao_ben_nome}".strip(" -")
        if (partes_ben["acao"] or acao_ben_nome)
        else ""
    )
    pt_ded_desc = " / ".join(
        p
        for p in [
            f"{partes_ded['programa']} - {prog_ded_nome}".strip(" -") if partes_ded["programa"] else "",
            f"{partes_ded['acao']} - {acao_ded_nome}".strip(" -") if partes_ded["acao"] else "",
            f"UO {partes_ded['uo']} - {uo_ded_nome}".strip(" -") if partes_ded["uo"] else "",
        ]
        if p
    )

    # Natureza, Fonte e Esfera Beneficiadas
    m_nat = re.search(
        r"Natureza\s+de\s+Despesa\s*(?:\n\s*)?Beneficiada\s*:\s*(\d\.\d\.\d{2}\.\d{2}(?:\.\d{2})?)",
        txt,
        re.IGNORECASE,
    )
    nat_ben_num = m_nat.group(1).strip() if m_nat else ""

    m_fonte = re.search(
        r"Fonte\s+de\s+Recurso\s+Beneficiada\s*:\s*(\d{3,4})",
        txt,
        re.IGNORECASE,
    )
    fonte_num = m_fonte.group(1).strip() if m_fonte else ""

    m_esfera = re.search(r"Esfera\s*:\s*([FSIO])\b", txt, re.IGNORECASE)
    esfera = m_esfera.group(1).upper() if m_esfera else ""

    # 3. Texto e Justificativa
    m_texto = re.search(
        r"\bTexto\s*:\s*(.+?)(?=\n\s*Justificativa\s*:|\n\s*Microrregi[ãa]o\s*:|\n\s*Autor\s*:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    texto_emenda = norm_espacos(m_texto.group(1)) if m_texto else ""

    m_just = re.search(
        r"\bJustificativa\s*:\s*(.+?)(?=\n\s*Microrregi[ãa]o\s*:|\n\s*Autor\s*:|\n\s*Entidade\s*:)",
        txt,
        re.IGNORECASE | re.DOTALL,
    )
    justificativa = norm_espacos(m_just.group(1)) if m_just else ""

    # 4. Rodapé da emenda: Microrregião, Autor (Partido) e Entidade
    cauda = txt[m_just.end():] if m_just else txt[-600:]

    m_micro = re.search(
        r"Microrregi[ãa]o\s*:\s*(.+?)(?=\s+Autor\s*:|\n|$)",
        cauda,
        re.IGNORECASE,
    )
    microrregiao = norm_espacos(m_micro.group(1)) if m_micro else ""

    m_autor = re.search(
        r"Autor\s*:\s*(.+?)(?=\n|$)",
        cauda,
        re.IGNORECASE,
    )
    autor_bruto = norm_espacos(m_autor.group(1)) if m_autor else item.get("deputado_secao", "")
    deputado = autor_bruto
    partido = ""
    m_part = re.match(r"^(Dep\.\s+.+?)\s*\(([^)]+)\)\s*$", autor_bruto)
    if m_part:
        deputado = norm_espacos(m_part.group(1))
        partido = norm_espacos(m_part.group(2))

    m_ent = re.search(
        r"Entidade\s*:\s*(.+?)(?=\n\s*Autor\s*:|\n\s*Microrregi[ãa]o\s*:|\n|$)",
        cauda,
        re.IGNORECASE,
    )
    entidade = norm_espacos(m_ent.group(1)) if m_ent else ""

    # Extrai CNPJ caso apareça na Entidade, no Texto ou na Justificativa
    cnpj = ""
    for fonte_cnpj in (entidade, texto_emenda, justificativa):
        m_c = CNPJ_RE.search(fonte_cnpj)
        if m_c:
            cnpj = m_c.group(0)
            break

    if not deputado:
        erros.append("sem_deputado")
    if not texto_emenda:
        erros.append("sem_texto_emenda")

    registro = {
        "indice_bloco": item["indice_bloco"],
        "pagina_inicial": item["pagina_inicial"],
        "numero_emenda": numero_emenda,
        "valor": valor_num,
        "acao": acao_beneficiada_full,
        "texto_emenda": texto_emenda,
        "justificativa": justificativa,
        "deputado": deputado,
        "partido": partido,
        "microrregiao": microrregiao,
        "entidade_declarada": entidade,
        "cnpj": cnpj,
        "fonte_numero": fonte_num,
        "esfera": esfera,
        "programa_beneficiado_numero": partes_ben["programa"],
        "programa_beneficiado_nome": prog_ben_nome,
        "uo_beneficiada_numero": partes_ben["uo"],
        "uo_beneficiada_nome": uo_ben_nome,
        "pt_beneficiado_numero": pt_ben,
        "natureza_beneficiada_numero": nat_ben_num,
        "pt_deduzido_numero": pt_ded,
        "pt_deduzido_nome_pdf": pt_ded_desc,
        "natureza_deduzida_numero": "",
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
                        "amostra": item["texto_bruto"][:450],
                    }
                )

    OUT_PATH.write_text(json.dumps(registros, ensure_ascii=False, indent=2), encoding="utf-8")
    ERRORS_PATH.write_text(json.dumps(erros_lista, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 3] Concluído: {len(registros)} emendas estruturadas | {len(erros_lista)} com alertas")


if __name__ == "__main__":
    main()
