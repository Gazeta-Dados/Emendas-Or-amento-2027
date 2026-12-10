import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

PARSED_PATH = Path("data/03_parsed/emendas_estruturadas.json")
ENRICH_PATH = Path("data/04_enriched/enriquecimento.json")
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
    # Colunas auxiliares úteis para checagem e cruzamento
    "CNPJ",
    "Micro-região",
    "Justificativa",
    "Programa de trabalho beneficiado (número)",
    "Origem classificação instituição",
    "Página inicial",
]


def main() -> None:
    FINAL_DIR.mkdir(parents=True, exist_ok=True)
    registros = json.loads(PARSED_PATH.read_text(encoding="utf-8"))
    enriquecimento = json.loads(ENRICH_PATH.read_text(encoding="utf-8"))

    linhas_finais = []
    for reg in registros:
        enr = enriquecimento.get(str(reg["indice_bloco"]), {})
        linhas_finais.append(
            {
                "Ação": reg["acao"],
                "Valor": reg["valor"],
                "Texto da emenda": reg["texto_emenda"],
                "Deputado": reg["deputado"],
                "Partido": reg["partido"],
                "Município contemplado": reg["municipio"],
                "Instituição contemplada": reg["instituicao"],
                "Natureza da instituição": enr.get("natureza_instituicao", ""),
                "Fonte (nome)": enr.get("fonte_nome", ""),
                "Fonte (número)": reg["fonte_numero"],
                "Número da emenda (número)": reg["numero_emenda"],
                "Programa beneficiado (nome)": reg["programa_beneficiado_nome"],
                "Programa beneficiado (número)": reg["programa_beneficiado_numero"],
                "Natureza do programa beneficiado (nome)": enr.get("natureza_beneficiada_nome", ""),
                "Natureza do programa beneficiado (número)": reg["natureza_beneficiada_numero"],
                "Programa de trabalho deduzido (nome)": enr.get("pt_deduzido_nome", ""),
                "Programa de trabalho deduzido (número)": reg["pt_deduzido_numero"],
                "Natureza deduzida (nome)": enr.get("natureza_deduzida_nome", ""),
                "Natureza deduzida (número)": reg["natureza_deduzida_numero"],
                "CNPJ": reg["cnpj"],
                "Micro-região": reg["microrregiao"],
                "Justificativa": reg["justificativa"],
                "Programa de trabalho beneficiado (número)": reg["pt_beneficiado_numero"],
                "Origem classificação instituição": enr.get("origem_classificacao", ""),
                "Página inicial": reg["pagina_inicial"],
            }
        )

    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUNAS, delimiter=";")
        writer.writeheader()
        writer.writerows(linhas_finais)

    JSON_PATH.write_text(json.dumps(linhas_finais, ensure_ascii=False, indent=2), encoding="utf-8")

    # Relatório de auditoria
    total = len(linhas_finais)
    valor_total = round(sum(float(x["Valor"] or 0) for x in linhas_finais), 2)
    vazios_por_coluna = {
        col: sum(1 for x in linhas_finais if x[col] in ("", None, 0, 0.0))
        for col in COLUNAS[:19]
    }
    auditoria = {
        "gerado_em": datetime.now(timezone.utc).isoformat(),
        "total_emendas": total,
        "valor_total_reais": valor_total,
        "por_natureza_instituicao": dict(Counter(x["Natureza da instituição"] for x in linhas_finais)),
        "top_10_deputados_emendas": Counter(x["Deputado"] for x in linhas_finais).most_common(10),
        "vazios_por_coluna_principal": vazios_por_coluna,
    }
    AUDIT_PATH.write_text(json.dumps(auditoria, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[Bloco 5] Concluído: {total} emendas | Valor total: R$ {valor_total:,.2f}")


if __name__ == "__main__":
    main()
