"""IA de Cotiza Fastly: lee la lista con un modelo multimodal (API de LM Studio), la separa en ítems
y la empareja con el catálogo por similitud de embeddings. RapidFuzz es la línea base sin IA."""
import json, os, re, threading, unicodedata
import numpy as np
from openai import OpenAI
from rapidfuzz import fuzz

LM_URL = os.getenv("LM_URL", "http://localhost:1234/v1")
LM_MODEL = os.getenv("LM_MODEL", "")   # modelo con visión; vacío = usar el cargado en LM Studio
LM_EMBED = os.getenv("LM_EMBED", "")   # modelo de embeddings multilingüe; vacío = usar el cargado
UMBRAL = float(os.getenv("UMBRAL", "0.70"))  # bajo este puntaje el ítem queda como "Revisar"
lm = OpenAI(base_url=LM_URL, api_key="lm-studio", timeout=240, max_retries=0)

EMBED_HINTS = ("embed", "bge-", "e5-", "minilm", "gte-", "jina-embeddings")
STOPWORDS = {"de", "del", "la", "el", "los", "las", "para", "con", "sin", "en", "por", "un", "una", "y", "a", "o", "x"}

PROMPT = (
    "Eres el asistente experto de mostrador de una ferretería chilena. "
    "Recibes una lista de materiales escrita a mano (foto) o como texto. "
    "Lee CADA línea con atención (los guiones al inicio son viñetas, NO signos negativos) y devuelve SOLO un arreglo JSON "
    "con un objeto por ítem, sin texto adicional ni explicaciones.\n"
    "Reglas estrictas para cada campo:\n"
    '- "texto": la línea leída completa sin el guion inicial.\n'
    '- "producto": nombre completo del producto en terminología de ferretería chilena SIN la cantidad inicial. '
    "Conserva SIEMPRE color, tipo, material o uso (ej: blanco, negro, humedad, madera, yeso-cartón, montante). "
    "Traduce modismos chilenos al nombre de catálogo: "
    "volcanita -> plancha yeso-cartón; volcanita verde/humedad -> plancha yeso-cartón RH zona húmeda; "
    "palo pino -> pino cepillado; huincha aisladora -> cinta aisladora; tornillo volcanita -> tornillo yeso-cartón; "
    "fierro -> fierro estriado.\n"
    '- "cantidad": número positivo si aparece al inicio de la línea, o null si NO trae cantidad (nunca inventes).\n'
    '- "unidad": solo si está escrita (sacos, cajas, galón, rollos, etc.), si no aparece usa null (NO inventes "sacos").\n'
    '- "medida": medidas, grosores, pesos o diámetros escritos (ej: "10 mm", "25 kg", "2x4", "8 mm"), o null si no hay.\n'
    "Ejemplo de salida válida:\n"
    '[{"texto": "6 volcanitas de 10", "producto": "plancha yeso-cartón ST", "cantidad": 6, "unidad": null, "medida": "10 mm"}, '
    '{"texto": "4 sacos cemento 25 kg", "producto": "cemento", "cantidad": 4, "unidad": "sacos", "medida": "25 kg"}, '
    '{"texto": "perfiles montante", "producto": "perfil montante", "cantidad": null, "unidad": null, "medida": null}]'
)

def es_embedding(model_id):
    low = str(model_id).lower()
    return any(h in low for h in EMBED_HINTS)

def norm(s):
    s = unicodedata.normalize("NFD", str(s).lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = re.sub(r"(\d)\s*[x×]\s*(\d)", r"\1 x \2", s)
    s = re.sub(r"(\d),(\d)", r"\1.\2", s)
    return " ".join(re.sub(r"[^a-z0-9. ]+", " ", s).split())

def quitar_cantidad_inicial(texto):
    t = str(texto or "").strip().lstrip("-•*–— ").strip()
    m = re.match(r"^\d+(?:[.,]\d+)?\s*(?:x|unidades?|un\.?)?\s+(.*)$", t, re.I)
    return m.group(1).strip() if m else t

def numeros(s):
    return set(re.findall(r"\b\d+(?:\.\d+)?\b", norm(s)))

def palabras_clave(s):
    return {w for w in norm(s).split() if len(w) > 1 and w not in STOPWORDS and not w.replace(".", "", 1).isdigit()}

def num(v):
    if v is None or v == "":
        return None
    try:
        f = abs(float(str(v).replace(",", ".")))
        if f == 0:
            return None
        return int(f) if f == int(f) else f
    except Exception:
        return None

def modelos():
    """(modelo de chat, modelo de embeddings) detectados en LM Studio; (None, None) si no responde."""
    try:
        ids = [m.id for m in lm.with_options(timeout=3).models.list().data]
    except Exception:
        return None, None
    chat = LM_MODEL or next((i for i in ids if not es_embedding(i)), None)
    emb = LM_EMBED or next((i for i in ids if es_embedding(i)), None)
    return chat, emb

def leer_con_ia(texto, data_url, chat):
    """Foto o texto -> lista de ítems (producto, cantidad, unidad, medida) con el modelo multimodal."""
    user = ([{"type": "text", "text": "Transcribe cada línea de esta lista de materiales y devuelve SOLO el arreglo JSON."},
             {"type": "image_url", "image_url": {"url": data_url}}] if data_url else texto)
    r = lm.chat.completions.create(model=chat, temperature=0, max_tokens=1800,
                                   messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": user}])
    contenido = re.sub(r"<think>.*?</think>", "", r.choices[0].message.content or "", flags=re.S)
    m = re.search(r"\[.*\]", contenido, re.S)
    if not m:
        raise ValueError("La IA no devolvió un listado JSON válido. Verifica que el modelo cargado tenga visión.")
    datos = json.loads(m.group(0))
    out = []
    for d in datos:
        if not isinstance(d, dict):
            continue
        linea = str(d.get("texto") or d.get("producto") or "").strip().lstrip("-•*–— ").strip()
        prod = str(d.get("producto") or "").strip()
        # Si el modelo dejó producto demasiado corto respecto a la línea (ej. "colón" o "perfiles"), respaldamos con la línea
        if not prod or len(palabras_clave(prod)) == 0:
            prod = quitar_cantidad_inicial(linea)
        out.append({
            "texto": linea,
            "producto": prod,
            "cantidad": num(d.get("cantidad")),
            "unidad": str(d.get("unidad") or "").strip(),
            "medida": str(d.get("medida") or "").strip(),
        })
    return out

def leer_simple(texto):
    """Plan B sin IA: una línea = un ítem; si parte con un número, es la cantidad."""
    out = []
    for linea in texto.splitlines():
        linea = linea.strip(" -•*–—\t")
        if linea:
            m = re.match(r"(\d+(?:[.,]\d+)?)\s*(?:x|unidades?|un\.?)?\s+(.*)", linea, re.I)
            out.append({"texto": linea, "producto": m.group(2) if m else linea, "unidad": "", "medida": "",
                        "cantidad": num(m.group(1).replace(",", ".")) if m else None})
    return out

_lock, _cache = threading.Lock(), {"clave": None, "m": None}

def prefijo_embed(modelo, es_consulta):
    low = str(modelo or "").lower()
    if "nomic" in low:
        return "search_query: " if es_consulta else "search_document: "
    if "e5" in low:
        return "query: " if es_consulta else "passage: "
    return ""

def embeddings(textos, modelo, es_consulta=True):
    pref = prefijo_embed(modelo, es_consulta)
    entrada = [pref + t for t in textos]
    r = lm.embeddings.create(model=modelo, input=entrada)
    m = np.array([d.embedding for d in sorted(r.data, key=lambda d: d.index)], dtype=float)
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)

def matriz_catalogo(cat, modelo):
    with _lock:
        clave = (modelo, tuple(p["sku"] for p in cat))
        if _cache["clave"] != clave:
            docs = [f"{p['nombre']} ({p.get('unidad', 'unidad')})" for p in cat]
            _cache.update(clave=clave, m=embeddings(docs, modelo, es_consulta=False))
        return _cache["m"]

def construir_consulta_ia(f):
    """Combina producto extraído, medida, unidad y palabras de la línea original sin perder detalles."""
    partes = [f.get("producto") or "", f.get("medida") or "", f.get("unidad") or ""]
    base = norm(" ".join(p for p in partes if p))
    linea_limpia = norm(quitar_cantidad_inicial(f.get("texto") or ""))
    # Agrega palabras o medidas de la línea original que el modelo pudiera haber omitido
    existentes = set(base.split())
    extras = [w for w in linea_limpia.split() if w not in existentes and w not in STOPWORDS]
    combinada = (base + " " + " ".join(extras)).strip()
    return combinada or linea_limpia or "x"

def emparejar(filas, cat, emb=None):
    """Por ítem: sku sugerido, confianza (0 a 1), 3 alternativas y el sku de la línea base sin IA."""
    consultas_ia = [construir_consulta_ia(f) for f in filas]
    consultas_base = [norm(quitar_cantidad_inicial(f.get("texto") or f.get("producto") or "")) or "x" for f in filas]
    cat_nums = [numeros(p["n"]) for p in cat]
    M = Q = None
    if emb:
        M = matriz_catalogo(cat, emb)
        Q = embeddings(consultas_ia, emb, es_consulta=True)
    out = []
    for i, q in enumerate(consultas_ia):
        q_base = consultas_base[i]
        # Línea base pura sin IA (RapidFuzz directo sobre la línea cruda)
        fz_base = np.array([fuzz.WRatio(q_base, p["n"]) / 100.0 for p in cat])
        sku_base = cat[int(np.argmax(fz_base))]["sku"]

        # Señal léxica sobre la consulta enriquecida por NLP
        lex = np.array([
            0.55 * (fuzz.token_set_ratio(q, p["n"]) / 100.0) + 0.45 * (fuzz.WRatio(q, p["n"]) / 100.0)
            for p in cat
        ])

        # Ajuste por coincidencia exacta de medidas numéricas (ej. 25 kg vs 42,5 kg; 10 mm vs 12,5 mm; 2x4; 8 mm)
        q_nums = numeros(q)
        med_adj = np.zeros(len(cat))
        if q_nums:
            for j, p_nums in enumerate(cat_nums):
                coinc = len(q_nums & p_nums)
                if coinc == len(q_nums):
                    med_adj[j] = 0.10
                elif coinc > 0:
                    med_adj[j] = 0.02
                else:
                    med_adj[j] = -0.18

        if Q is None:
            score = np.clip(lex + med_adj, 0.0, 0.99)
        else:
            # Calibración para embeddings multilingües (nomic-embed-text-v2-moe / bge-m3 / e5)
            sem = np.clip((M @ Q[i] - 0.35) / 0.45, 0.0, 1.0)
            score = np.clip(0.55 * sem + 0.45 * lex + med_adj, 0.0, 0.99)

        orden = [int(j) for j in np.argsort(-score)]
        conf = float(score[orden[0]])
        # Si la consulta es demasiado genérica (ej. solo "planchas") o hay empate técnico en una consulta corta, marcar para revisión
        if len(palabras_clave(q)) <= 1 and not q_nums:
            conf = min(conf, max(0.40, UMBRAL - 0.08))
        out.append({
            "sku": cat[orden[0]]["sku"],
            "confianza": round(conf, 2),
            "alternativas": [cat[j]["sku"] for j in orden[:3]],
            "sku_base": sku_base,
        })
    return out
