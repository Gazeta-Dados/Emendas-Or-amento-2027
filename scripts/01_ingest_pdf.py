import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pdfplumber
import requests

CONFIG_PATH = Path("config/fontes.json")
RAW_DIR = Path("data/01_raw")
PDF_PATH = RAW_DIR / "diario_emendas.pdf"
PAGES_PATH = RAW_DIR / "paginas.jsonl"
MANIFEST_PATH = RAW_DIR / "manifest.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def baixar_pdf(url: str, destino: Path) -> None:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; DataJournalismBot/1.0)"
    }
    resp = requests.get(url, headers=headers, timeout=180, stream=True)
    resp.raise_for_status()
    with destino.open("wb") as f:
        for chunk in resp.iter_content(chunk_size=1024 * 256):
            if chunk:
                f.write(chunk)


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    url = cfg["pdf_url"]

    print(f"[Bloco 1] Baixando PDF: {url}")
    baixar_pdf(url, PDF_PATH)
    novo_hash = sha256_file(PDF_PATH)

    if MANIFEST_PATH.exists() and PAGES_PATH.exists():
        manifest_antigo = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if manifest_antigo.get("sha256") == novo_hash:
            print("[Bloco 1] SHA-256 inalterado. Reaproveitando paginas.jsonl existente.")
            PDF_PATH.unlink(missing_ok=True)
            return

    print("[Bloco 1] Extraindo texto das páginas com pdfplumber...")
    total_paginas = 0
    with pdfplumber.open(PDF_PATH) as pdf, PAGES_PATH.open("w", encoding="utf-8") as out:
        total_paginas = len(pdf.pages)
        for idx, page in enumerate(pdf.pages, start=1):
            texto = page.extract_text(x_tolerance=2, y_tolerance=3) or ""
            registro = {"pagina": idx, "texto": texto}
            out.write(json.dumps(registro, ensure_ascii=False) + "\n")
            if idx % 100 == 0 or idx == total_paginas:
                print(f"  -> {idx}/{total_paginas} páginas extraídas")

    manifest = {
        "pdf_url": url,
        "sha256": novo_hash,
        "total_paginas": total_paginas,
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Remove o PDF bruto após extrair para não estourar limite de tamanho do GitHub
    PDF_PATH.unlink(missing_ok=True)
    print(f"[Bloco 1] Concluído: {total_paginas} páginas salvas em {PAGES_PATH}")


if __name__ == "__main__":
    main()
