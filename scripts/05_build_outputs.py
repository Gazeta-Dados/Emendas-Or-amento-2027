import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

PARSED_PATH = Path("data/03_parsed/emendas_estruturadas.json")
ENRICH_PATH = Path("data/04_enriched/enriquecimento.json")
TOTAIS_PDF_PATH = Path("data/02_split/totais_por_autor_pdf.json")
FINAL_DIR = Path("data/final")
CSV_PATH = FINAL_DIR / "emendas_orcamento_es_2027.csv"
JSON_PATH = FINAL_DIR / "emendas_orcamento_es_2027.json"
AUDIT_PATH = FINAL_DIR / "auditoria.json"

COLUNAS = [
    "Ação",
    "Valor",
    "Texto da emenda",
    "Deputado",
    "Partido",
    "Município contemplado",
    "Instituição contemplada",
    "Natureza da instituição",
    "Fonte (nome)",
    "Fonte (número)",
    "Número da emenda (número)",
    "Programa beneficiado (nome)",
    "Programa beneficiado (número)",
    "Natureza do programa beneficiado (nome)",
    "Natureza do programa beneficiado (número)",
    "Programa de trabalho deduzido (nome)",
    "Programa de trabalho deduzido (número)",
    "Natureza deduzida (nome)",
    "Natureza deduzida (número)",
    # Colunas auxiliares de conferência e cruzamento
    "CNPJ",
    "Micro-região",
    "UO beneficiada",
    "Programa de trabalho beneficiado (número)",
    "Justificativa",
    "Origem classificação instituição",
    "Página inicial",
]


def main() -> None:
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    registros = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    enriquecimento = json.loads(ENRICH_PATH.read_text(encoding="utf-8"))
    totais_pdf = json.loads(TOTAIS_PDF_PATH.read_text(encoding="utf-8")) if TOTAIS_PDF_PATH.exists() else []

    linhas_finais = []
    for reg in registros:
        enr = enriquecimento.get(str(reg.get("indice_bloco", "")), {})
        uo_ben_desc = (
            f"{reg.get('uo_beneficiada_numero', '')} - {reg.get('uo_beneficiada_nome', '')}".strip(" -")
            if reg.get("uo_beneficiada_numero")
            else ""
        )

        linhas_finais.append(
            {
                "Ação": reg.get("acao", ""),
                "Valor": reg.get("valor", 0.0),
                "Texto da emenda": reg.get("texto_emenda", ""),
                "Deputado": reg.get("deputado", ""),
                "Partido": reg.get("partido", ""),
                "Município contemplado": enr.get("municipio_contemplado", ""),
                "Instituição contemplada": enr.get("instituicao_contemplada", ""),
                "Natureza da instituição": enr.get("natureza_instituicao", ""),
                "Fonte (nome)": enr.get("fonte_nome", ""),
                "Fonte (número)": reg.get("fonte_numero", ""),
                "Número da emenda (número)": reg.get("numero_emenda", ""),
                "Programa beneficiado (nome)": reg.get("programa_beneficiado_nome", ""),
                "Programa beneficiado (número)": reg.get("programa_beneficiado_numero", ""),
                "Natureza do programa beneficiado (nome)": enr.get("natureza_beneficiada_nome", ""),
                "Natureza do programa beneficiado (número)": reg.get("natureza_beneficiada_numero", ""),
                "Programa de trabalho deduzido (nome)": enr.get("pt_deduzido_nome", ""),
                "Programa de trabalho deduzido (número)": reg.get("pt_deduzido_numero", ""),
                "Natureza deduzida (nome)": enr.get("natureza_deduzida_nome", ""),
                "Natureza deduzida (número)": reg.get("natureza_deduzida_numero", ""),
                "CNPJ": reg.get("cnpj", ""),
                "Micro-região": reg.get("microrregiao", ""),
                "UO beneficiada": uo_ben_desc,
                "Programa de trabalho beneficiado (número)": reg.get("pt_beneficiado_numero", ""),
                "Justificativa": reg.get("justificativa", ""),
                "Origem classificação instituição": enr.get("origem_classificacao", ""),
                "Página inicial": reg.get("pagina_inicial", ""),
            }
        )

    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUNAS, delimiter=";")
        writer.writeheader()
        writer.writerows(linhas_finais)

    JSON_PATH.write_text(json.dumps(linhas_finais, ensure_ascii=False, indent=2), encoding="utf-8")

    # Conferência cruzada por deputado contra os totais impressos no próprio PDF
    extraido_qtd = Counter(x["Deputado"] for x in linhas_finais)
    extraido_val = defaultdict(float)
    for x in linhas_finais:
        extraido_val[x["Deputado"]] += float(x["Valor"] or 0)

    conferencia_deputados = []
    divergencias = 0
    for item in totais_pdf:
        dep = item["deputado"]
        qtd_ext = extraido_qtd.get(dep, 0)
        val_ext = round(extraido_val.get(dep, 0.0), 2)
        qtd_ok = qtd_ext == item["qtd_emendas_pdf"]
        val_ok = abs(val_ext - item["valor_total_pdf"]) < 0.05
        if not (qtd_ok and val_ok):
            divergencias += 1
        conferencia_deputados.append(
            {
                "deputado": dep,
                "qtd_pdf": item["qtd_emendas_pdf"],
                "qtd_extraida": qtd_ext,
                "valor_pdf": item["valor_total_pdf"],
                "valor_extraido": val_ext,
                "status": "OK" if (qtd_ok and val_ok) else "DIVERGENTE",
            }
        )

    total = len(linhas_finais)
    valor_total = round(sum(float(x["Valor"] or 0) for x in linhas_finais), 2)
    vazios_por_coluna = {
        col: sum(1 for x in linhas_finais if x[col] in ("", None, 0, 0.0))
        for col in COLUNAS[:19]
    }

    auditoria = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "total_emendas_extraidas": total,
        "valor_total_reais": valor_total,
        "deputados_conferidos": len(conferencia_deputados),
        "deputados_com_divergencia": divergencias,
        "observacao_natureza_deduzida": (
            "O relatório 'EMENDAS POR AUTOR (GERAL)' da Ales informa apenas a Natureza de Despesa "
            "Beneficiada; por isso as duas colunas de Natureza deduzida permanecem em branco."
        ),
        "por_natureza_instituicao": dict(Counter(x["Natureza da instituição"] for x in linhas_finais)),
        "top_15_municipios": Counter(x["Município contemplado"] for x in linhas_finais).most_common(15),
        "vazios_por_coluna_principal": vazios_por_coluna,
        "conferencia_por_deputado": conferencia_deputados,
    }
    AUDIT_PATH.write_text(json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 5] Concluído: {total} emendas | Valor total: R$ {valor_total:,.2f} | Divergências: {divergencias}")


if __name__ == "__main__":
    main()
