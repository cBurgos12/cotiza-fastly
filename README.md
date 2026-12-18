# Cotiza Fastly

Asistente web con Inteligencia Artificial para mostradores de ferreterías y corralones. Lee la lista de materiales de un cliente (foto manuscrita o texto de WhatsApp), extrae productos, cantidades y medidas, y genera una cotización borrador con nivel de confianza para que el vendedor revise, ajuste y envíe en minutos.

---

## Arquitectura y justificación del modelo de IA

- **Backend:** Python + FastAPI (`main.py`), SQLAlchemy con SQLite (`cotiza.db`, compatible con PostgreSQL vía `DATABASE_URL`) y sesiones con contraseñas hasheadas (`PBKDF2-SHA256`).
- **Frontend:** React + Vite (`frontend/`), interfaz web responsive utilizable desde computador de mostrador o celular.
- **Modelo multimodal (Visión + NLP):** `Qwen2.5-VL-7B-Instruct` (`Q4_K_M`) corriendo localmente en **LM Studio**. Se eligió por su alta precisión leyendo letra manuscrita en español, seguimiento estricto de formato JSON y ejecución 100% local (las fotos de clientes no salen del computador ni entrenan modelos externos, alineado con la Ley 21.719). Para equipos con 8 GB de RAM se puede usar `Qwen2.5-VL-3B-Instruct` o `Gemma 3 4B`.
- **Emparejamiento semántico (Embeddings):** `text-embedding-nomic-embed-text-v2-moe` (o `bge-m3`), combinado con coincidencia léxica y validación exacta de medidas numéricas (`10 mm`, `25 kg`, `2x4`, `16 A`).
- **Línea base sin IA:** `RapidFuzz` (`WRatio`), calculada en paralelo para cada ítem y comparada automáticamente en el panel **Métricas** y en `evaluar.py`.

---

## Requisitos previos

1. **Python 3.10+** y **Node.js 18+**.
2. **LM Studio** instalado con dos modelos cargados simultáneamente en la pestaña **Developer / Model Server** (puerto `1234`):
   - **Visión:** `Qwen2.5-VL-7B-Instruct` (ícono de ojo, cuantización `Q4_K_M`).
   - **Embeddings multilingüe:** `text-embedding-nomic-embed-text-v2-moe` (o `bge-m3`).
   - Activar el servidor local (**Status: Running** en `http://127.0.0.1:1234`).

---

## Instalación y ejecución paso a paso

```powershell
# 1. Clonar el repositorio y entrar a la carpeta
git clone <URL_DEL_REPOSITORIO>
cd cotiza-fastly-eval4

# 2. Instalar dependencias de Python
pip install -r requirements.txt

# 3. Compilar la interfaz web React
cd frontend
npm install
npm run build
cd ..

# 4. Iniciar el servidor FastAPI
uvicorn main:app --port 8000
```

Abre **http://localhost:8000** en el navegador.

### Credenciales iniciales
- **Dueño** (acceso completo + pestaña **Métricas** y monitoreo MLOps): `dueno@losaromos.cl` / `cotiza2026`
- **Vendedor** (mostrador): `vendedor@losaromos.cl` / `cotiza2026`

*(Si deseas recargar el catálogo tras editar `catalogo.csv`, borra `cotiza.db` antes de iniciar `uvicorn`.)*

---

## Evaluación reproducible del modelo (30 casos etiquetados)

El proyecto incluye `pruebas/casos_prueba.json` (30 casos etiquetados en las 8 categorías del catálogo de 300 productos) y el script `evaluar.py` para medir **acierto Top-1**, **acierto Top-3**, **comparación vs. RapidFuzz**, **recall en detección de ítems ambiguos/sin cantidad** y **latencia**:

```powershell
# Con LM Studio encendido (evalúa IA + embeddings contra RapidFuzz):
python evaluar.py

# Solo línea base sin IA (RapidFuzz):
python evaluar.py --sin-ia
```

Los resultados detallados se guardan en `pruebas/resultados_evaluacion.json`.

---

## Pantallas y persistencia

1. **Acceso:** inicio de sesión por usuario y contraseña (`usuarios`).
2. **Nueva cotización:** subida de foto manuscrita (con casilla de consentimiento Ley 21.719, redimensionado Pillow y purga automática a los 30 días) o texto pegado.
3. **Revisión y ajuste:** muestra texto leído, 3 sugerencias de la IA, buscador rápido por fila sobre los 300 productos (`productos`), nivel de confianza y alertas en ámbar bajo el umbral (`UMBRAL=0.70`). Permite copiar para WhatsApp o descargar en PDF.
4. **Catálogo:** consulta interna de los 300 productos con código SKU, unidad, precio y filtros por categoría.
5. **Historial:** búsqueda por cliente o N°, estado `Borrador`/`Enviada` y botón **Ver / Copiar** (`cotizaciones`).
6. **Métricas y monitoreo IA (dueño):** tiempo mediano vs. línea base, % de aciertos a la primera IA vs. RapidFuzz y tabla de monitoreo en tiempo real (`logs_detecciones`).

---

## Limitaciones reconocidas

- **Caligrafía extrema o fotos borrosas/oscuras:** puede introducir errores de OCR (ej. confundir palabras manuscritas parecidas); por eso el diseño mantiene revisión humana obligatoria bajo el umbral de confianza.
- **Latencia en hardware local:** en equipos sin GPU dedicada, leer una foto con un modelo 7B puede demorar varios segundos (mitigable usando `Qwen2.5-VL-3B-Instruct` o aceleración GPU en LM Studio).
- **Ítems genéricos o sin cantidad:** entradas como «5 planchas» o «brochas» son inherentemente ambiguas y siempre requieren decisión del vendedor.
- **Alcance MVP:** no incluye inventario/stock en tiempo real, facturación electrónica ni integración ERP (documentado fuera de alcance).

---

## Documentación adicional en el repositorio

- `PLAN_CICLO_DE_VIDA.md`: Plan de ciclo de vida MLOps (versionado, monitoreo, re-entrenamiento y roles técnicos).
- `PRIVACIDAD_Y_CONSENTIMIENTO.md`: Declaración de consentimiento y resguardo de datos (Ley 21.719).
- `.env.example`: Variables de entorno configurables.
