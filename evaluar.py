"""Evaluación reproducible del modelo de Cotiza Fastly sobre 30 casos etiquetados.

Uso:
  python evaluar.py          # Evalúa con LM Studio (IA + embeddings) contra línea base RapidFuzz
  python evaluar.py --sin-ia # Evalúa solo la línea base sin IA (RapidFuzz)
"""
import argparse, csv, json, statistics, sys, time
from pathlib import Path

import ia

BASE = Path(__file__).parent
CASOS_PATH = BASE / "pruebas" / "casos_prueba.json"
SALIDA_PATH = BASE / "pruebas" / "resultados_evaluacion.json"


def cargar_catalogo():
    with open(BASE / "catalogo.csv", encoding="utf-8") as f:
        return [
            {
                "sku": r["sku"],
                "nombre": r["nombre"],
                "unidad": (r.get("unidad") or "unidad").strip(),
                "precio": int(r["precio"]),
                "n": ia.norm(r["nombre"]),
            }
            for r in csv.DictReader(f)
        ]


def main():
    parser = argparse.ArgumentParser(description="Evalúa Cotiza Fastly sobre casos de prueba etiquetados.")
    parser.add_argument("--sin-ia", action="store_true", help="Ejecuta solo la línea base sin IA (RapidFuzz).")
    args = parser.parse_args()

    cat = cargar_catalogo()
    casos = json.loads(CASOS_PATH.read_text(encoding="utf-8"))
    chat, emb = (None, None) if args.sin_ia else ia.modelos()

    usar_ia = bool(chat) and not args.sin_ia
    if not args.sin_ia and not chat:
        print("[AVISO] LM Studio no respondió en", ia.LM_URL, "-> ejecutando en modo --sin-ia (RapidFuzz).")

    print(f"Catálogo: {len(cat)} productos | Casos: {len(casos)} | Modo: {'IA (' + str(chat) + ')' if usar_ia else 'Sin IA (RapidFuzz)'}")
    if usar_ia:
        print(f"Embeddings: {emb or 'No detectado (solo léxico)'}")

    ok_top1 = 0
    ok_top3 = 0
    ok_base = 0
    tp_rev = fp_rev = fn_rev = 0
    latencias = []
    detalles = []

    # En modo IA podemos leer todo en lotes pequeños (5 líneas por llamada) para simular listas reales y acelerar
    lote_tam = 5 if usar_ia else 1
    for inicio in range(0, len(casos), lote_tam):
        lote = casos[inicio : inicio + lote_tam]
        t0 = time.time()
        texto_lote = "\n".join(c["texto"] for c in lote)
        if usar_ia:
            filas = ia.leer_con_ia(texto_lote, "", chat)
            if len(filas) != len(lote):
                # Fallback individual si el lote no devolvió exactamente el mismo número de ítems
                filas = [ia.leer_con_ia(c["texto"], "", chat)[0] for c in lote]
        else:
            filas = ia.leer_simple(texto_lote)
        matches = ia.emparejar(filas, cat, emb if usar_ia else None)
        dur = (time.time() - t0) / len(lote)

        for c, f_it, m_it in zip(lote, filas, matches):
            latencias.append(dur)
            revisar = m_it["confianza"] < ia.UMBRAL or f_it["cantidad"] is None
            acierto_1 = m_it["sku"] == c["sku_esperado"]
            acierto_3 = c["sku_esperado"] in m_it["alternativas"]
            acierto_b = m_it["sku_base"] == c["sku_esperado"]

            ok_top1 += int(acierto_1)
            ok_top3 += int(acierto_3)
            ok_base += int(acierto_b)

            if c["debe_revisar"] and revisar:
                tp_rev += 1
            elif (not c["debe_revisar"]) and revisar:
                fp_rev += 1
            elif c["debe_revisar"] and (not revisar):
                fn_rev += 1

            detalles.append({
                "id": c["id"],
                "texto": c["texto"],
                "sku_esperado": c["sku_esperado"],
                "sku_predicho": m_it["sku"],
                "sku_base": m_it["sku_base"],
                "confianza": m_it["confianza"],
                "acierto_top1": acierto_1,
                "acierto_top3": acierto_3,
                "acierto_base": acierto_b,
                "debe_revisar": c["debe_revisar"],
                "marco_revisar": revisar,
            })

    n = len(casos)
    pct = lambda x: round(100 * x / n, 1) if n else 0.0
    prec_rev = round(100 * tp_rev / (tp_rev + fp_rev), 1) if (tp_rev + fp_rev) else None
    rec_rev = round(100 * tp_rev / (tp_rev + fn_rev), 1) if (tp_rev + fn_rev) else None

    resumen = {
        "modo": "IA" if usar_ia else "sin_IA",
        "modelo_chat": chat,
        "modelo_embed": emb,
        "catalogo_productos": len(cat),
        "total_casos": n,
        "acierto_top1_pct": pct(ok_top1),
        "acierto_top3_pct": pct(ok_top3),
        "acierto_linea_base_rapidfuzz_pct": pct(ok_base),
        "precision_alerta_revisar_pct": prec_rev,
        "recall_alerta_revisar_pct": rec_rev,
        "latencia_mediana_s_por_item": round(statistics.median(latencias), 3),
        "latencia_promedio_s_por_item": round(sum(latencias) / len(latencias), 3),
        "detalles": detalles,
    }

    SALIDA_PATH.write_text(json.dumps(resumen, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== RESULTADOS DE EVALUACIÓN ===")
    print(f"Aciertos Top-1 (primera opción): {ok_top1}/{n} ({resumen['acierto_top1_pct']}%)")
    print(f"Aciertos Top-3 (sugerencias):    {ok_top3}/{n} ({resumen['acierto_top3_pct']}%)")
    print(f"Línea base pura RapidFuzz:       {ok_base}/{n} ({resumen['acierto_linea_base_rapidfuzz_pct']}%)")
    print(f"Recall en ítems a revisar:       {rec_rev}% (detectó {tp_rev}/{tp_rev + fn_rev} casos ambiguos o sin cantidad)")
    print(f"Latencia mediana por ítem:       {resumen['latencia_mediana_s_por_item']} s")
    print(f"Reporte guardado en:             {SALIDA_PATH}")


if __name__ == "__main__":
    main()
