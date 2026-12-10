import json
import re
from pathlib import Path

PAGES_PATH = Path("data/01_raw/paginas.jsonl")
SPLIT_DIR = Path("data/02_split")
OUT_PATH = SPLIT_DIR / "emendas_raw.jsonl"
TOTAIS_PATH = SPLIT_DIR / "totais_por_autor_pdf.json"

# Cabeçalhos e rodapés repetitivos do relatório "EMENDAS POR AUTOR (GERAL)"
RUIDO_PAGINA_RE = re.compile(
    r"^(?:ASSEMBLEIA LEGISLATIVA|ESP[ÍI]RITO SANTO|EMENDAS POR AUTOR\s*\(GERAL\)|"
    r"P[áa]gina\s+\d+\s+de\s+\d+|DI[ÁA]RIO DO PODER LEGISLATIVO.*)$",
    re.IGNORECASE,
)

# Linha de título de seção por deputado (ex.: "Dep. Adilson Espindula")
CABECALHO_DEPUTADO_RE = re.compile(r"^(Dep\.\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][^\n(]{2,60})$")

# Linha de fechamento por deputado (ex.: "TOTAL: 53 emenda(s) 14.510.500,73")
TOTAL_AUTOR_RE = re.compile(
    r"TOTAL:\s*(\d+)\s*emenda\(s\)\s*(\d{1,3}(?:\.\d{3})*,\d{2})",
    re.IGNORECASE,
)


def valor_br_para_float(valor_str: str) -> float:
    return float(valor_str.replace(".", "").replace(",", "."))


def limpar_pagina_relatorio(texto: str) -> tuple[str, str | None]:
    """Remove cabeçalhos institucionais e detecta abertura de novo deputado na página."""
    deputado_detectado = None
    linhas_limpas = []

    for linha in texto.splitlines():
        s = linha.strip()
        if not s:
            continue
        if RUIDO_PAGINA_RE.match(s):
            continue
        m_dep = CABECALHO_DEPUTADO_RE.match(s)
        if m_dep:
            deputado_detectado = m_dep.group(1).strip()
            continue
        linhas_limpas.append(s)

    return "\n".join(linhas_limpas), deputado_detectado


def main() -> None:
    SPLIT_DIR.mkdir(parents=True, exist_ok=True)

    paginas = []
    with PAGES_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            paginas.append(json.loads(line))

    deputado_atual = ""
    partes = []

    for p in paginas:
        texto_limpo, novo_dep = limpar_pagina_relatorio(p["texto"])
        if novo_dep:
            deputado_atual = novo_dep
            partes.append(f"\n[[DEPUTADO:{deputado_atual}]]\n")
        partes.append(f"\n[[PAGINA:{p['pagina']}]]\n{texto_limpo}")

    texto_completo = "\n".join(partes)

    # Divide exatamente na palavra isolada "EMENDA" (início de cada ficha)
    blocos = re.split(r"(?m)^EMENDA\s*$", texto_completo)

    emendas = []
    totais_pdf = []
    pagina_corrente = 1
    deputado_corrente = ""

    for trecho in blocos:
        deps_no_trecho = re.findall(r"\[\[DEPUTADO:([^\]]+)\]\]", trecho)
        pags_no_trecho = re.findall(r"\[\[PAGINA:(\d+)\]\]", trecho)

        # Se este trecho contém apenas o cabeçalho antes da 1ª emenda, atualiza estado
        if "Controle" not in trecho and "Protocolo" not in trecho:
            if deps_no_trecho:
                deputado_corrente = deps_no_trecho[-1].strip()
            if pags_no_trecho:
                pagina_corrente = int(pags_no_trecho[-1])
            continue

        pag_ini = int(pags_no_trecho[0]) if pags_no_trecho else pagina_corrente
        dep_bloco = deputado_corrente

        # Captura eventuais linhas de TOTAL: N emenda(s) VALOR dentro deste bloco
        for m_tot in TOTAL_AUTOR_RE.finditer(trecho):
            totais_pdf.append(
                {
                    "deputado": dep_bloco,
                    "qtd_emendas_pdf": int(m_tot.group(1)),
                    "valor_total_pdf": valor_br_para_float(m_tot.group(2)),
                }
            )

        # Atualiza estado para a próxima emenda caso mude de deputado no fim deste bloco
        if deps_no_trecho:
            deputado_corrente = deps_no_trecho[-1].strip()
        if pags_no_trecho:
            pagina_corrente = int(pags_no_trecho[-1])

        texto_limpo_bloco = re.sub(r"\[\[(?:PAGINA|DEPUTADO):[^\]]+\]\]\n?", "", trecho)
        texto_limpo_bloco = TOTAL_AUTOR_RE.sub("", texto_limpo_bloco).strip()

        emendas.append(
            {
                "indice_bloco": len(emendas) + 1,
                "pagina_inicial": pag_ini,
                "deputado_secao": dep_bloco,
                "texto_bruto": texto_limpo_bloco,
            }
        )

    with OUT_PATH.open("w", encoding="utf-8") as out:
        for item in emendas:
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    TOTAIS_PATH.write_text(json.dumps(totais_pdf, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 2] Concluído: {len(emendas)} emendas isoladas em {OUT_PATH}")


if __name__ == "__main__":
    main()
