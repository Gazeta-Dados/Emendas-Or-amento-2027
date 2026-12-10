import json
import re
from pathlib import Path

PAGES_PATH = Path("data/01_raw/paginas.jsonl")
SPLIT_DIR = Path("data/02_split")
OUT_PATH = SPLIT_DIR / "emendas_raw.jsonl"

INICIO_EMENDA_RE = re.compile(r"(?=OR[CÇ]AMENTO\s+20\d{2}\s+Protocolo:)", re.IGNORECASE)
CABECALHO_DPL_RE = re.compile(
    r"^(?:DI[ÁA]RIO DO PODER LEGISLATIVO.*|VIT[ÓO]RIA,\s+\d{1,2}\s+DE\s+.*|P[áa]gina\s+\d+\s*(?:de\s+\d+)?)$",
    re.IGNORECASE,
)


def limpar_linhas_pagina(texto: str) -> str:
    linhas_limpas = []
    for linha in texto.splitlines():
        if CABECALHO_DPL_RE.match(linha.strip()):
            continue
        linhas_limpas.append(linha)
    return "\n".join(linhas_limpas)


def main() -> None:
    SPLIT_DIR.mkdir(parents=True, exist_ok=True)

    paginas = []
    with PAGES_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            paginas.append(json.loads(line))

    # Monta texto único com marcadores discretos de página
    partes = []
    for p in paginas:
        texto_limpo = limpar_linhas_pagina(p["texto"])
        partes.append(f"\n[[PAGINA:{p['pagina']}]]\n{texto_limpo}")
    texto_completo = "\n".join(partes)

    blocos = INICIO_EMENDA_RE.split(texto_completo)
    emendas = []
    pagina_atual = 1

    for trecho in blocos:
        marcadores = re.findall(r"\[\[PAGINA:(\d+)\]\]", trecho)
        if not re.match(r"^\s*OR[CÇ]AMENTO\s+20\d{2}\s+Protocolo:", trecho, re.IGNORECASE):
            if marcadores:
                pagina_atual = int(marcadores[-1])
            continue

        pag_ini = int(marcadores[0]) if marcadores else pagina_atual
        if marcadores:
            pagina_atual = int(marcadores[-1])

        texto_sem_marcador = re.sub(r"\[\[PAGINA:\d+\]\]\n?", "", trecho).strip()
        emendas.append(
            {
                "indice_bloco": len(emendas) + 1,
                "pagina_inicial": pag_ini,
                "texto_bruto": texto_sem_marcador,
            }
        )

    with OUT_PATH.open("w", encoding="utf-8") as out:
        for item in emendas:
            out.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"[Bloco 2] Concluído: {len(emendas)} emendas isoladas em {OUT_PATH}")


if __name__ == "__main__":
    main()
