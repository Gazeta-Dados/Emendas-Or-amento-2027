import json
import re
import time
import unicodedata
from pathlib import Path

import requests

CONFIG_PATH = Path("config/fontes.json")
DICT_PATH = Path("config/dicionarios_orcamento.json")
IN_PATH = Path("data/03_parsed/emendas_estruturadas.json")
ENRICH_DIR = Path("data/04_enriched")
OUT_PATH = ENRICH_DIR / "enriquecimento.json"
CACHE_CNPJ_PATH = ENRICH_DIR / "cache_cnpj.json"
MISSING_CODES_PATH = ENRICH_DIR / "codigos_sem_nome.json"

TERMOS_PUBLICA = [
    "MUNICIPIO DE", "PREFEITURA", "FUNDO MUNICIPAL", "SECRETARIA DE",
    "SECRETARIA MUNICIPAL", "SECRETARIA ESTADUAL", "ESTADO DO ESPIRITO SANTO",
    "CAMARA MUNICIPAL", "AUTARQUIA", "CONSORCIO PUBLICO", "CONSORCIO INTERMUNICIPAL",
    "DEFENSORIA PUBLICA", "MINISTERIO PUBLICO", "TRIBUNAL DE", "UNIVERSIDADE FEDERAL",
    "INSTITUTO FEDERAL", "HOSPITAL ESTADUAL", "SERVICO AUTONOMO DE AGUA", "SAAE",
]

TERMOS_ONG = [
    "ASSOCIACAO", "INSTITUTO", "APAE", "PESTALOZZI", "SANTA CASA", "FUNDACAO",
    "ASILO", "LAR DOS", "LAR DA", "FEDERACAO", "SINDICATO", "PASTORAL", "IGREJA",
    "PAROQUIA", "MITRA", "CRUZ VERMELHA", "CONSELHO COMUNITARIO", "MOVIMENTO",
    "LIGA ", "CLUBE ", "ENTIDADE", "PROJETO SOCIAL", "ABRIGO", "CASA DE APOIO",
    "HOSPITAL FILANTROPICO", "IRMANDADE", "SOCIEDADE BENEFICENTE", "OBRA SOCIAL",
]

TERMOS_PRIVADA = [
    " LTDA", " S/A", " S.A", " EIRELI", " EPP", " ME ", "COOPERATIVA", "EMPRESA ",
]


def normalizar_ascii(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).upper()


def consultar_cnpj_brasilapi(cnpj: str, cache: dict, delay: float) -> dict | None:
    digitos = re.sub(r"\D", "", cnpj or "")
    if len(digitos) != 14:
        return None
    if digitos in cache:
        return cache[digitos]

    url = f"https://brasilapi.com.br/api/cnpj/v1/{digitos}"
    try:
        resp = requests.get(url, timeout=15)
        time.sleep(delay)
        if resp.status_code == 200:
            data = resp.json()
            info = {
                "codigo_natureza_juridica": str(data.get("codigo_natureza_juridica") or ""),
                "natureza_juridica": data.get("natureza_juridica") or "",
                "razao_social": data.get("razao_social") or "",
            }
            cache[digitos] = info
            return info
        if resp.status_code == 404:
            cache[digitos] = {"erro": "404"}
            return cache[digitos]
    except Exception:
        return None
    return None


def classificar_por_natureza_juridica(cod: str) -> str | None:
    dig = re.sub(r"\D", "", cod or "")
    if not dig:
        return None
    if dig.startswith("1"):
        return "Pública"
    if dig.startswith("3"):
        return "ONG"
    if dig.startswith("2"):
        return "Privada"
    return None


def classificar_instituicao(reg: dict, cache_cnpj: dict, usar_api: bool, delay: float) -> tuple[str, str]:
    nome_norm = normalizar_ascii(reg.get("instituicao", ""))
    texto_norm = normalizar_ascii(reg.get("texto_emenda", ""))
    cnpj = reg.get("cnpj", "")

    if not nome_norm:
        return "Pública", "sem_entidade_recurso_direto"

    # 1. Regra forte para entes públicos explícitos
    if any(t in nome_norm for t in TERMOS_PUBLICA):
        return "Pública", "regra_nome_publica"

    # 2. Consulta oficial por CNPJ (natureza jurídica Receita Federal)
    if usar_api and cnpj:
        info = consultar_cnpj_brasilapi(cnpj, cache_cnpj, delay)
        if info and info.get("codigo_natureza_juridica"):
            cls = classificar_por_natureza_juridica(info["codigo_natureza_juridica"])
            if cls:
                return cls, f"receita_cnpj:{info['codigo_natureza_juridica']}"

    # 3. Fallback determinístico por texto e nome
    if "SEM FINS ECONOMICOS" in texto_norm or "SEM FINS LUCRATIVOS" in texto_norm:
        return "ONG", "regra_texto_sem_fins_lucrativos"
    if any(t in nome_norm for t in TERMOS_ONG):
        return "ONG", "regra_nome_ong"
    if any(t in f" {nome_norm} " for t in TERMOS_PRIVADA):
        return "Privada", "regra_nome_privada"

    return "Revisar", "indefinido"


def resolver_lista_codigos(codigos_str: str, mapa: dict, faltantes: set) -> str:
    if not codigos_str:
        return ""
    nomes = []
    for cod in [c.strip() for c in codigos_str.split("|") if c.strip()]:
        nome = mapa.get(cod, "")
        if not nome:
            faltantes.add(cod)
        nomes.append(nome)
    return " | ".join(n for n in nomes if n)


def main() -> None:
    ENRICH_DIR.mkdir(parents=True, exist_ok=True)
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    dicionario = json.loads(DICT_PATH.read_text(encoding="utf-8"))
    registros = json.loads(IN_PATH.read_text(encoding="utf-8"))

    cache_cnpj = {}
    if CACHE_CNPJ_PATH.exists():
        cache_cnpj = json.loads(CACHE_CNPJ_PATH.read_text(encoding="utf-8"))

    usar_api = bool(cfg.get("usar_api_cnpj", True))
    delay = float(cfg.get("delay_api_cnpj_seg", 0.6))

    faltantes_fontes = set()
    faltantes_naturezas = set()
    faltantes_pts = set()

    saida = {}
    for idx, reg in enumerate(registros, start=1):
        chave = str(reg["indice_bloco"])
        nat_inst, origem_cls = classificar_instituicao(reg, cache_cnpj, usar_api, delay)

        saida[chave] = {
            "fonte_nome": resolver_lista_codigos(
                reg["fonte_numero"], dicionario.get("fontes", {}), faltantes_fontes
            ),
            "natureza_beneficiada_nome": resolver_lista_codigos(
                reg["natureza_beneficiada_numero"], dicionario.get("naturezas", {}), faltantes_naturezas
            ),
            "natureza_deduzida_nome": resolver_lista_codigos(
                reg["natureza_deduzida_numero"], dicionario.get("naturezas", {}), faltantes_naturezas
            ),
            "pt_deduzido_nome": resolver_lista_codigos(
                reg["pt_deduzido_numero"], dicionario.get("programas_trabalho", {}), faltantes_pts
            ),
            "natureza_instituicao": nat_inst,
            "origem_classificacao": origem_cls,
        }

        if idx % 100 == 0:
            CACHE_CNPJ_PATH.write_text(json.dumps(cache_cnpj, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  -> {idx}/{len(registros)} emendas enriquecidas")

    CACHE_CNPJ_PATH.write_text(json.dumps(cache_cnpj, ensure_ascii=False, indent=2), encoding="utf-8")
    OUT_PATH.write_text(json.dumps(saida, ensure_ascii=False, indent=2), encoding="utf-8")

    faltantes = {
        "fontes_sem_nome": sorted(faltantes_fontes),
        "naturezas_sem_nome": sorted(faltantes_naturezas),
        "programas_trabalho_deduzidos_sem_nome": sorted(faltantes_pts),
    }
    MISSING_CODES_PATH.write_text(json.dumps(faltantes, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 4] Concluído. Códigos sem nome registrados em {MISSING_CODES_PATH}")


if __name__ == "__main__":
    main()
