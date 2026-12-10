import hashlib
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import pdfplumber
import requests

CONFIG_PATH = Path("config/fontes.json")
INPUT_DIR = Path("input")
RAW_DIR = Path("data/01_raw")
PDF_TEMP_PATH = RAW_DIR / "diario_emendas.pdf"
PAGES_PATH = RAW_DIR / "paginas.jsonl"
MANIFEST_PATH = RAW_DIR / "manifest.json"


def sha256_file(path: Path) -> str:
    """Calcula o hash SHA-256 do arquivo em blocos para evitar alto uso de memória."""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def normalizar_url_download(url: str) -> str:
    """Converte links de compartilhamento do Google Drive em link de download direto."""
    m = re.search(r"drive\.google\.com/file/d/([a-zA-Z0-9_-]+)", url)
    if m:
        file_id = m.group(1)
        return f"https://drive.google.com/uc?export=download&id={file_id}"
    return url


def localizar_pdf_local() -> Path | None:
    """Procura qualquer arquivo PDF colocado manualmente na pasta input/."""
    if not INPUT_DIR.exists():
        return None
    pdfs = sorted(INPUT_DIR.glob("*.pdf"))
    return pdfs[0] if pdfs else None


def gravar_stream_pdf(resp: requests.Response, destino: Path) -> None:
    """Valida se o fluxo começa com %PDF- e grava no disco em blocos."""
    resp.raise_for_status()
    chunks = resp.iter_content(chunk_size=1024 * 256)
    primeiro_chunk = next(chunks, b"")

    if not primeiro_chunk.lstrip().startswith(b"%PDF-"):
        raise ValueError("A resposta recebida não é um arquivo PDF válido (sem assinatura %PDF-).")

    try:
        with destino.open("wb") as f:
            f.write(primeiro_chunk)
            for chunk in chunks:
                if chunk:
                    f.write(chunk)
    except Exception:
        destino.unlink(missing_ok=True)
        raise


def buscar_proxies_br(limite: int = 25) -> list[str]:
    """Busca uma lista atualizada de proxies públicos localizados no Brasil."""
    fontes_proxies = [
        "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/countries/BR/data.txt",
        "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=6000&country=BR&ssl=all&anonymity=all",
    ]
    candidatos = []
    for fonte in fontes_proxies:
        try:
            r = requests.get(fonte, timeout=15)
            if r.status_code == 200:
                for linha in r.text.splitlines():
                    proxy = linha.strip().replace("http://", "").replace("https://", "")
                    if re.match(r"^\d{1,3}(?:\.\d{1,3}){3}:\d{2,5}$", proxy) and proxy not in candidatos:
                        candidatos.append(proxy)
        except Exception:
            continue
    return candidatos[:limite]


def baixar_com_contorno_bloqueio(url: str, destino: Path) -> str:
    """
    Tenta baixar o PDF em cascata para contornar bloqueio de IP estrangeiro:
    1) Conexão direta -> 2) Relays HTTP públicos -> 3) Proxies públicos do Brasil.
    """
    url_final = normalizar_url_download(url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/pdf,*/*;q=0.8",
    }

    # 1. Tentativa direta (timeout curto de conexão para falhar rápido se houver bloqueio de IP)
    print(f"[Bloco 1] Tentativa 1 (direta): {url_final}")
    try:
        with requests.get(url_final, headers=headers, timeout=(15, 180), stream=True) as resp:
            gravar_stream_pdf(resp, destino)
            return url_final
    except Exception as exc:
        print(f"  -> Falhou na conexão direta ({type(exc).__name__}). Tentando relays...")

    # 2. Tentativa via relays públicos (evita faixa de IP do GitHub/Azure)
    relays = [
        ("CodeTabs", f"https://api.codetabs.com/v1/proxy?quest={quote(url_final, safe='')}"),
        ("AllOrigins", f"https://api.allorigins.win/raw?url={quote(url_final, safe='')}"),
    ]
    for nome_relay, url_relay in relays:
        print(f"[Bloco 1] Tentativa 2 (relay {nome_relay})...")
        try:
            with requests.get(url_relay, headers=headers, timeout=(20, 180), stream=True) as resp:
                gravar_stream_pdf(resp, destino)
                print(f"  -> Download concluído via {nome_relay}!")
                return f"relay:{nome_relay}:{url_final}"
        except Exception as exc:
            print(f"  -> Relay {nome_relay} indisponível ({type(exc).__name__}).")

    # 3. Tentativa via proxies públicos situados no Brasil
    proxies_br = buscar_proxies_br(limite=25)
    print(f"[Bloco 1] Tentativa 3: testando {len(proxies_br)} proxies públicos do Brasil...")
    for idx, proxy in enumerate(proxies_br, start=1):
        proxies_dict = {"http": f"http://{proxy}", "https": f"http://{proxy}"}
        try:
            with requests.get(
                url_final,
                headers=headers,
                proxies=proxies_dict,
                timeout=(10, 120),
                stream=True,
            ) as resp:
                gravar_stream_pdf(resp, destino)
                print(f"  -> Download concluído via proxy BR ({proxy})!")
                return f"proxy_br:{proxy}:{url_final}"
        except Exception:
            if idx % 5 == 0:
                print(f"  -> {idx}/{len(proxies_br)} proxies testados sem sucesso...")

    raise RuntimeError("Todas as rotas automáticas (direta, relays e proxies BR) falharam.")


def extrair_paginas(pdf_path: Path, origem: str, novo_hash: str) -> None:
    """Extrai o texto página por página com pdfplumber e grava em paginas.jsonl."""
    print(f"[Bloco 1] Extraindo texto das páginas com pdfplumber (origem: {origem})...")
    total_paginas = 0
    paginas_com_texto = 0
    with pdfplumber.open(pdf_path) as pdf, PAGES_PATH.open("w", encoding="utf-8") as out:
        total_paginas = len(pdf.pages)
        for idx, page in enumerate(pdf.pages, start=1):
            texto = page.extract_text(x_tolerance=2, y_tolerance=3) or ""
            if len(texto.strip()) > 30:
                paginas_com_texto += 1
            registro = {"pagina": idx, "texto": texto}
            out.write(json.dumps(registro, ensure_ascii=False) + "\n")
            if idx % 100 == 0 or idx == total_paginas:
                print(f"  -> {idx}/{total_paginas} páginas extraídas")

    if total_paginas > 0 and paginas_com_texto == 0:
        raise RuntimeError(
            "O PDF extraído não possui camada de texto selecionável (arquivo em formato de imagem). "
            "Use o PDF original do Diário Oficial."
        )

    manifest = {
        "origem": origem,
        "sha256": novo_hash,
        "total_paginas": total_paginas,
        "paginas_com_texto": paginas_com_texto,
        "atualizado_em": datetime.now(timezone.utc).isoformat(),
    }
    MANIFEST_PATH.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"[Bloco 1] Concluído: {total_paginas} páginas salvas em {PAGES_PATH} "
        f"({paginas_com_texto} com texto)"
    )


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    # 1. Prioridade máxima: PDF enviado localmente na pasta input/
    pdf_local = localizar_pdf_local()
    if pdf_local is not None:
        print(f"[Bloco 1] PDF local detectado em {pdf_local}")
        shutil.copy2(pdf_local, PDF_TEMP_PATH)
        novo_hash = sha256_file(PDF_TEMP_PATH)

        if MANIFEST_PATH.exists() and PAGES_PATH.exists():
            manifest_antigo = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
            if manifest_antigo.get("sha256") == novo_hash:
                print("[Bloco 1] SHA-256 inalterado. Reaproveitando paginas.jsonl existente.")
                PDF_TEMP_PATH.unlink(missing_ok=True)
                return

        extrair_paginas(PDF_TEMP_PATH, f"local:{pdf_local.name}", novo_hash)
        PDF_TEMP_PATH.unlink(missing_ok=True)

        # Remove o PDF da pasta input/ após extrair para não manter binário pesado no Git
        if cfg.get("remover_pdf_input_apos_extrair", True):
            pdf_local.unlink(missing_ok=True)
            print(f"[Bloco 1] Arquivo temporário {pdf_local} removido após extração.")
        return

    # 2. Segunda opção: URL alternativa (GitHub Release / Google Drive) ou URL da Ales
    url_alt = (cfg.get("pdf_url_alternativa") or "").strip()
    url_oficial = (cfg.get("pdf_url") or "").strip()
    url_alvo = url_alt if url_alt else url_oficial

    if not url_alvo:
        print("[Bloco 1] ERRO: Nenhum PDF em input/ e nenhuma URL configurada em config/fontes.json.")
        sys.exit(1)

    try:
        origem_download = baixar_com_contorno_bloqueio(url_alvo, PDF_TEMP_PATH)
    except Exception as exc:
        print("\n" + "=" * 72)
        print("[Bloco 1] NÃO FOI POSSÍVEL BAIXAR O PDF AUTOMATICAMENTE")
        print(f"Motivo: {exc}")
        print("Se o arquivo for muito grande para relays/proxies gratuitos:")
        print("  Opção A: Faça upload do PDF na pasta 'input/' do repositório e rode o Bloco 1.")
        print("  Opção B: Suba o PDF em uma 'Release' do GitHub (até 2 GB) e cole o link")
        print("           em 'pdf_url_alternativa' no arquivo config/fontes.json.")
        print("=" * 72 + "\n")
        raise SystemExit(1) from exc

    novo_hash = sha256_file(PDF_TEMP_PATH)
    if MANIFEST_PATH.exists() and PAGES_PATH.exists():
        manifest_antigo = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        if manifest_antigo.get("sha256") == novo_hash:
            print("[Bloco 1] SHA-256 inalterado. Reaproveitando paginas.jsonl existente.")
            PDF_TEMP_PATH.unlink(missing_ok=True)
            return

    extrair_paginas(PDF_TEMP_PATH, origem_download, novo_hash)
    PDF_TEMP_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
