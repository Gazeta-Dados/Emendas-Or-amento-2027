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

MUNICIPIOS_ES = [
    "Afonso Cláudio", "Água Doce do Norte", "Águia Branca", "Alegre", "Alfredo Chaves",
    "Alto Rio Novo", "Anchieta", "Apiacá", "Aracruz", "Atílio Vivácqua",
    "Baixo Guandu", "Barra de São Francisco", "Boa Esperança", "Bom Jesus do Norte",
    "Brejetuba", "Cachoeiro de Itapemirim", "Cariacica", "Castelo", "Colatina",
    "Conceição da Barra", "Conceição do Castelo", "Divino de São Lourenço",
    "Domingos Martins", "Dores do Rio Preto", "Ecoporanga", "Fundão",
    "Governador Lindenberg", "Guaçuí", "Guarapari", "Ibatiba", "Ibiraçu",
    "Ibitirama", "Iconha", "Irupi", "Itaguaçu", "Itapemirim", "Itarana",
    "Iúna", "Jaguaré", "Jerônimo Monteiro", "João Neiva", "Laranja da Terra",
    "Linhares", "Mantenópolis", "Marataízes", "Marechal Floriano", "Marilândia",
    "Mimoso do Sul", "Montanha", "Mucurici", "Muniz Freire", "Muqui",
    "Nova Venécia", "Pancas", "Pedro Canário", "Pinheiros", "Piúma",
    "Ponto Belo", "Presidente Kennedy", "Rio Bananal", "Rio Novo do Sul",
    "Santa Leopoldina", "Santa Maria de Jetibá", "Santa Teresa", "São Domingos do Norte",
    "São Gabriel da Palha", "São José do Calçado", "São Mateus", "São Roque do Canaã",
    "Serra", "Sooretama", "Vargem Alta", "Venda Nova do Imigrante", "Viana",
    "Vila Pavão", "Vila Valério", "Vila Velha", "Vitória",
]

ALIASES_MUNICIPIOS = {
    "ATILIO VICQUA": "Atílio Vivácqua",
    "ATILIO VIVACAQUA": "Atílio Vivácqua",
    "SAO JOSE DOS CALCADO": "São José do Calçado",
    "SAO JOSE DO CALCADO": "São José do Calçado",
    "DIVINO SAO LOURENCO": "Divino de São Lourenço",
    "CONCEICAO DE CASTELO": "Conceição do Castelo",
    "LARANHA DA TERRA": "Laranja da Terra",
    "VIOLA - VELHA": "Vila Velha",
    "SERRRA": "Serra",
    "ARACUZ": "Aracruz",
    "MARECHAL FLORIANO": "Marechal Floriano",
    "SANTA TEREZA": "Santa Teresa",
    "CACHOEIRO DE ITAPEMIRIM": "Cachoeiro de Itapemirim",
    "CACHOEIRENSE": "Cachoeiro de Itapemirim",
    "VARGEM-ALTENSE": "Vargem Alta",
    "LINDENBERGUENSE": "Governador Lindenberg",
    "MUQUIENSE": "Muqui",
    "CARIACIQUENSE": "Cariacica",
    "IUNENSE": "Iúna",
    "CALCADENSE": "São José do Calçado",
    "MARTINENSE": "Domingos Martins",
    "PANQUENSE": "Pancas",
    "PINHEIRENSE": "Pinheiros",
    "MIMOSENSE": "Mimoso do Sul",
}

# Entidades e unidades hospitalares/culturais com sede fixa conhecida no ES
ENTIDADE_PARA_MUNICIPIO = {
    "HIMABA": "Vila Velha",
    "ALZIR BERNARDINO ALVES": "Vila Velha",
    "HINSG": "Vitória",
    "NOSSA SENHORA DA GLORIA": "Vitória",
    "HOSPITAL DORIO SILVA": "Serra",
    "JAYME DOS SANTOS NEVES": "Serra",
    "HOSPITAL DA POLICIA MILITAR": "Vitória",
    "HPM": "Vitória",
    "ADAUTO BOTELHO": "Cariacica",
    "HOSPITAL EVANGELICO DE VILA VELHA": "Vila Velha",
    "HOSPITAL EVANGELICO DE CACHOEIRO": "Cachoeiro de Itapemirim",
    "HOSPITAL EVANGELICO DE SANTA MARIA DE JETIBA": "Santa Maria de Jetibá",
    "HOSPITAL EVANGELICO DE SANTA LEOPOLDINA": "Santa Leopoldina",
    "HOSPITAL APOSTOLO PEDRO": "Mimoso do Sul",
    "HOSPITAL MADRE REGINA PROTMANN": "Santa Teresa",
    "HOSPITAL MADRE REGINA PROTMAN": "Santa Teresa",
    "HOSPITAL PADRE MAXIMO": "Venda Nova do Imigrante",
    "HOSPITAL SAO CAMILO": "Aracruz",
    "HOSPITAL SAO JOSE": "Colatina",
    "HOSPITAL RIO DOCE": "Linhares",
    "FUNDACAO BENEFICENTE RIO DOCE": "Linhares",
    "HOSPITAL GERAL DE LINHARES": "Linhares",
    "ALCEU MELGACO FILHO": "Barra de São Francisco",
    "ROBERTO ARNIZAUT SILVARES": "São Mateus",
    "HOSPITAL SAO BRAZ": "Itarana",
    "HOSPITAL CRISTO REI": "Boa Esperança",
    "SANTA CASA DE MISERICORDIA DE VITORIA": "Vitória",
    "PRO-MATRE": "Vitória",
    "HUCAM": "Vitória",
    "SANTA CASA DE MISERICORDIA DE CACHOEIRO": "Cachoeiro de Itapemirim",
    "SANTA CASA DE CACHOEIRO": "Cachoeiro de Itapemirim",
    "SANTA CASA DE MISERICORDIA DE COLATINA": "Colatina",
    "SANTA CASA DE MISERICORDIA DE GUACUI": "Guaçuí",
    "SANTA CASA DE GUACUI": "Guaçuí",
    "SANTA CASA DE MISERICORDIA DE CASTELO": "Castelo",
    "SANTA CASA DE IUNA": "Iúna",
    "SANTA CASA DE MISERICORDIA JESUS MARIA JOSE": "Muniz Freire",
    "INDEPENDENTE DE BOA VISTA": "Cariacica",
    "MOCIDADE UNIDA DA GLORIA": "Vila Velha",
    "PEGA NO SAMBA": "Vitória",
    "CHEGOU O QUE FALTAVA": "Vitória",
    "UNIDOS DE JUCUTUQUARA": "Vitória",
    "ANDARAI": "Vitória",
    "CHEGA MAIS": "Vitória",
    "INDEPENDENTE DE EUCALIPTO": "Vitória",
    "ROSAS DE OURO": "Serra",
    "MOCIDADE SERRANA": "Serra",
    "SALDANHA DA GAMA": "Vitória",
    "VITORIA FUTEBOL CLUBE": "Vitória",
    "SERRA FUTEBOL CLUBE": "Serra",
    "PROSPERIDADE FUTEBOL CLUBE": "Vargem Alta",
    "VITORIA DOWN": "Vitória",
    "CARIACICA DOWN": "Cariacica",
    "VOVO CHICO": "Vitória",
    "VOVO CHIQUINHO": "Vitória",
    "PRAIA DO CANTO": "Vitória",
    "ALBERGUE MARTIM LUTERO": "Vitória",
    "MONSENHOR ALONSO": "Vitória",
    "LAR IRMA SCHEILLA": "Colatina",
    "LAR IRMA SCHEILA": "Colatina",
    "VOVO SIMEAO": "Colatina",
    "ASILO JOAO XXIII": "Cachoeiro de Itapemirim",
    "LAR FREI PEDRO": "Muqui",
    "NINHO DE AMOR": "Afonso Cláudio",
    "LAR VOVO IZALINA": "Itapemirim",
    "VALE DO BENEVENTE": "Alfredo Chaves",
    "MORRO DA VARGEM": "Ibiraçu",
    "AUGUSTO RUSCHI": "Santa Teresa",
}

TERMOS_PUBLICA = [
    "MUNICIPIO DE", "PREFEITURA", "FUNDO MUNICIPAL", "SECRETARIA DE ESTADO",
    "SECRETARIA MUNICIPAL", "SECRETARIA ESTADUAL", "ESTADO DO ESPIRITO SANTO",
    "CAMARA MUNICIPAL", "AUTARQUIA", "CONSORCIO PUBLICO", "CONSORCIO INTERMUNICIPAL",
    "DEFENSORIA PUBLICA", "MINISTERIO PUBLICO", "TRIBUNAL DE", "UNIVERSIDADE FEDERAL",
    "INSTITUTO FEDERAL", "HOSPITAL ESTADUAL", "POLICIA MILITAR", "POLICIA CIVIL",
    "POLICIA CIENTIFICA", "CORPO DE BOMBEIROS", "DIRETORIA DE SAUDE DA POLICIA",
    "GUARDA MUNICIPAL", "CONSELHO TUTELAR", "UNIDADE BASICA DE SAUDE",
    "UNIDADE DE SAUDE", "PRONTO ATENDIMENTO", "CENTRO DE ATENCAO PSICOSSOCIAL",
    "CENTRAL ESTADUAL DE TRANSPLANTES", "HOSPITAL INFANTIL NOSSA SENHORA DA GLORIA",
    "HOSPITAL DORIO SILVA", "HOSPITAL JAYME DOS SANTOS NEVES",
]

TERMOS_ONG = [
    "ASSOCIACAO", "ASSOC.", "ASSOC ", "INSTITUTO", "INSTITUICAO", "APAE",
    "PESTALOZZI", "SANTA CASA", "FUNDACAO", "FUND ", "ASILO", "LAR ",
    "FEDERACAO", "SINDICATO", "SIND ", "PASTORAL", "IGREJA", "PAROQUIA",
    "MITRA", "CRUZ VERMELHA", "CONSELHO COMUNITARIO", "CONSELHO DE ESCOLA",
    "CONSELHO PINHEIRENSE", "MOVIMENTO", "LIGA ", "CLUBE ", "ENTIDADE",
    "PROJETO ", "ABRIGO", "CASA DE APOIO", "CASA LAR", "CASA DO IDOSO",
    "CASA DO VOVO", "CASA DE NOSSA SENHORA", "CASA BOM SAMARITANO",
    "IRMANDADE", "SOCIEDADE", "OBRA SOCIAL", "OBRAS SOCIAIS", "ONG ",
    "OSCIP", "CENTRO SOCIAL", "CENTRO CULTURAL", "CENTRO DE VIVENCIA",
    "CENTRO DE FORMACAO", "CENTRO DE DESENVOLVIMENTO", "CENTRO ASSISTENCIAL",
    "CENTRO ESPORTIVO", "CENTRO DESPORTIVO", "GREMIO", "ESCOLA DE SAMBA",
    "ACADEMIA ", "COLONIA DE PESCADORES", "TEMPLO ", "UNIAO DE ", "UNIAO BRASILEIRA",
    "REDE DE ", "REDE AMOR", "GRUPO ", "CARITAS", "COMUNIDADE TERAPEUTICA",
    "ESCOLINHA", "MOTO CLUBE", "MOSTEIRO", "EDUCANDARIO", "INCUBADORA",
    "AGENCIA ADVENTISTA", "AGENCIA DE DESENVOLVIMENTO", "AGENCIA NACIONAL",
    "COMISSAO ESPIRITO SANTENSE", "CAMARA DE COMERCIO", "SINESTESIA",
    "POLINIZA", "HUMANIZA BRASIL", "CORRENTE DO BEM", "GUARDIOES DO MESTRE",
    "ELEVE NA CIDADE", "MOVA-SE", "VALE DOS ORNITORRINCOS", "HOSPITAL APOSTOLO PEDRO",
    "HOSPITAL EVANGELICO", "HOSPITAL INFANTIL FRANCISCO DE ASSIS", "HOSPITAL PADRE MAXIMO",
    "HOSPITAL SAO CAMILO", "HOSPITAL SAO JOSE", "HOSPITAL RIO DOCE",
    "HOSPITAL MADRE REGINA", "HOSPITAL SAO BRAZ", "HOSPITAL CRISTO REI",
    "HOSPITAL E MATERNIDADE SAGRADO CORACAO",
]

TERMOS_PRIVADA = [
    " LTDA", " S/A", " S.A", " EIRELI", " EPP", " ME ", "COOPERATIVA", "EMPRESA ",
]


def normalizar_ascii(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in nfkd if not unicodedata.combining(c)).upper()


def montar_indice_municipios() -> list[tuple[str, str]]:
    """Retorna pares (PADRAO_ASCII, Nome Oficial), ordenados do maior para o menor nome."""
    pares = []
    for nome in MUNICIPIOS_ES:
        pares.append((normalizar_ascii(nome), nome))
    for alias, oficial in ALIASES_MUNICIPIOS.items():
        pares.append((normalizar_ascii(alias), oficial))
    pares.sort(key=lambda x: len(x[0]), reverse=True)
    return pares


INDICE_MUNICIPIOS = montar_indice_municipios()


def buscar_municipio_no_texto(texto_norm: str) -> str:
    if not texto_norm:
        return ""
    for padrao, oficial in INDICE_MUNICIPIOS:
        # Evita falso positivo de "SERRA" dentro de "SERRANA" ou "SERRA PELADA" / "SERRA DOURADA"
        if padrao == "SERRA":
            if re.search(
                r"\b(?:MUNICIPIO\s+DA\s+SERRA|MUNICIPIO\s+DE\s+SERRA|DA\s+SERRA|EM\s+SERRA|"
                r"NA\s+SERRA|DE\s+SERRA|SERRA\s*/\s*ES|SERRA\s*-\s*ES|APAE\s+DA\s+SERRA)\b",
                texto_norm,
            ):
                return "Serra"
            continue
        if re.search(rf"\b{re.escape(padrao)}\b", texto_norm):
            return oficial
    return ""


def inferir_municipio(reg: dict) -> str:
    ent_norm = normalizar_ascii(reg.get("entidade_declarada", ""))
    txt_norm = normalizar_ascii(reg.get("texto_emenda", ""))
    just_norm = normalizar_ascii(reg.get("justificativa", ""))
    micro_norm = normalizar_ascii(reg.get("microrregiao", ""))

    # 1. Prioriza menção explícita no Texto da Emenda (onde costuma constar o local da execução)
    mun = buscar_municipio_no_texto(txt_norm)
    if mun:
        return mun

    # 2. Procura na Entidade declarada
    mun = buscar_municipio_no_texto(ent_norm)
    if mun:
        return mun

    # 3. Procura na Justificativa
    mun = buscar_municipio_no_texto(just_norm)
    if mun:
        return mun

    # 4. Procura por hospitais / instituições com sede única conhecida
    combinado = f"{ent_norm} {txt_norm} {just_norm}"
    for chave, oficial in ENTIDADE_PARA_MUNICIPIO.items():
        if chave in combinado:
            return oficial

    # 5. Abrangência estadual
    if micro_norm == "ESTADO" or "TODO O ESTADO" in txt_norm or "ESTADO DO ESPIRITO SANTO" in txt_norm:
        return "Estadual / Abrangência geral"

    return "Não especificado"


def inferir_instituicao(reg: dict, municipio: str) -> str:
    ent = (reg.get("entidade_declarada") or "").strip()
    if ent:
        return ent

    txt = reg.get("texto_emenda") or ""
    uo_nome = (reg.get("uo_beneficiada_nome") or "").strip()

    # Tenta capturar órgão público nominal citado no texto
    padroes_publicos = [
        r"(Fundo\s+Municipal\s+de\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç\s]+?(?:de|do|da)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç\s]+?)(?=[,.;(]|$)",
        r"(Prefeitura\s+(?:Municipal\s+)?(?:de|do|da)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç\s]+?)(?=[,.;(]|$)",
        r"(Secretaria\s+Municipal\s+de\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç\s]+?)(?=[,.;(]|$)",
        r"(Munic[íi]pio\s+(?:de|do|da)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç\s]+?)(?=[,.;(/]|$)",
        r"(Hospital\s+(?:Estadual\s+)?[A-ZÁÉÍÓÚÂÊÔÃÕÇa-záéíóúâêôãõç.\s-]+?)(?=[,.;(/]|$)",
        r"(Pol[íi]cia\s+(?:Militar|Civil|Cient[íi]fica)[^,.;(]*)",
        r"(Centro\s+de\s+Aten[çc][ãa]o\s+Psicossocial[^,.;(]*)",
        r"(Central\s+Estadual\s+de\s+Transplantes[^,.;(]*)",
    ]
    for pat in padroes_publicos:
        m = re.search(pat, txt, re.IGNORECASE)
        if m:
            candidato = re.sub(r"\s+", " ", m.group(1)).strip(" -")
            if 5 <= len(candidato) <= 110:
                return candidato

    if municipio and municipio not in ("Estadual / Abrangência geral", "Não especificado"):
        return f"Prefeitura / Órgão Público ({municipio})"

    if uo_nome:
        return f"{uo_nome} (Execução Direta)"

    return "Órgão Público Estadual (Execução Direta)"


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


def classificar_instituicao(
    reg: dict, instituicao: str, cache_cnpj: dict, usar_api: bool, delay: float
) -> tuple[str, str]:
    ent_declarada = (reg.get("entidade_declarada") or "").strip()
    nome_norm = normalizar_ascii(instituicao)
    texto_norm = normalizar_ascii(reg.get("texto_emenda", ""))
    cnpj = reg.get("cnpj", "")

    # 1. Quando a ficha do PDF não traz linha "Entidade:", trata-se de repasse fundo a fundo ou execução direta
    if not ent_declarada:
        return "Pública", "sem_campo_entidade_execucao_publica"

    # 2. Regras fortes para entes públicos explícitos
    if any(t in nome_norm for t in TERMOS_PUBLICA):
        return "Pública", "regra_nome_publica"

    # 3. Consulta oficial por CNPJ (Natureza Jurídica na Receita Federal)
    if usar_api and cnpj:
        info = consultar_cnpj_brasilapi(cnpj, cache_cnpj, delay)
        if info and info.get("codigo_natureza_juridica"):
            cls = classificar_por_natureza_juridica(info["codigo_natureza_juridica"])
            if cls:
                return cls, f"receita_cnpj:{info['codigo_natureza_juridica']}"

    # 4. Regras determinísticas para entidades privadas vs. terceiro setor (ONG)
    if any(t in f" {nome_norm} " for t in TERMOS_PRIVADA) or re.match(r"^\d{2}\.\d{3}\.\d{3}\s+", nome_norm):
        return "Privada", "regra_nome_privada"

    if "SEM FINS ECONOMICOS" in texto_norm or "SEM FINS LUCRATIVOS" in texto_norm or "FILANTROPIC" in texto_norm:
        return "ONG", "regra_texto_sem_fins_lucrativos"

    if any(t in nome_norm for t in TERMOS_ONG):
        return "ONG", "regra_nome_ong"

    # 5. Modalidade da despesa 3.3.50 / 4.4.50 é exclusiva de transferências a instituições privadas sem fins lucrativos
    nat_num = reg.get("natureza_beneficiada_numero", "")
    if nat_num.startswith(("3.3.50.", "4.4.50.")):
        return "ONG", f"regra_modalidade_50:{nat_num}"

    return "Revisar", "indefinido"


def resolver_codigo(cod: str, mapa: dict, faltantes: set) -> str:
    if not cod:
        return ""
    nome = mapa.get(cod, "")
    if not nome:
        faltantes.add(cod)
    return nome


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
        municipio = inferir_municipio(reg)
        instituicao = inferir_instituicao(reg, municipio)
        nat_inst, origem_cls = classificar_instituicao(
            reg, instituicao, cache_cnpj, usar_api, delay
        )

        pt_ded_nome = reg.get("pt_deduzido_nome_pdf") or resolver_codigo(
            reg.get("pt_deduzido_numero", ""), dicionario.get("programas_trabalho", {}), faltantes_pts
        )

        saida[chave] = {
            "municipio_contemplado": municipio,
            "instituicao_contemplada": instituicao,
            "natureza_instituicao": nat_inst,
            "origem_classificacao": origem_cls,
            "fonte_nome": resolver_codigo(
                reg.get("fonte_numero", ""), dicionario.get("fontes", {}), faltantes_fontes
            ),
            "natureza_beneficiada_nome": resolver_codigo(
                reg.get("natureza_beneficiada_numero", ""), dicionario.get("naturezas", {}), faltantes_naturezas
            ),
            "natureza_deduzida_nome": resolver_codigo(
                reg.get("natureza_deduzida_numero", ""), dicionario.get("naturezas", {}), faltantes_naturezas
            ),
            "pt_deduzido_nome": pt_ded_nome,
        }

        if idx % 200 == 0 or idx == len(registros):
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
