# Plan de Ciclo de Vida (MLOps) — Cotiza Fastly

**Asignatura:** Aplicaciones de Inteligencia Artificial (TI2082) · **Evaluación Sumativa 4** · **Fecha:** 18-12-2026  
**Proyecto:** Cotiza Fastly (asistente IA de mostrador para ferreterías en Los Ángeles, Chile)

## 1. Versionado de modelo, código y datos
- **Código y prompts (Git):** El backend (`main.py`, `ia.py`), el frontend (`frontend/src/`) y el prompt de extracción de ferretería chilena se versionan en Git con etiquetas semánticas (`v1.0.0`, `v1.1.0`) y ramas por mejora.
- **Modelos de IA:** Se registra explícitamente el identificador y cuantización exacta de cada modelo local en LM Studio (ej. `qwen2.5-vl-7b-instruct @ Q4_K_M` y `nomic-embed-text-v2-moe @ Q8_0`) dentro de `.env.example` y en cada registro de la tabla `logs_detecciones`.
- **Datos y catálogo:** El catálogo (`catalogo.csv`, 300 productos con `sku, nombre, unidad, precio`) y el conjunto de prueba etiquetado (`pruebas/casos_prueba.json`, 30 casos) se versionan junto al código con respaldo histórico antes de cada actualización de precios o productos (escalable a DVC cuando crezcan las imágenes etiquetadas).

## 2. Monitoreo en operación
El sistema registra métricas automáticas en la tabla `logs_detecciones` y en `cotizaciones`, visibles en la pestaña **Métricas** del rol `dueño`:
- **Calidad de negocio:** % de ítems correctos a la primera con IA frente a la línea base sin IA (`RapidFuzz`) — meta ≥ 85% — y porcentaje de ítems corregidos por el vendedor.
- **Eficiencia:** tiempo mediano total por cotización frente a la línea base (meta ≤ 10 min) y latencia mediana de lectura de LM Studio (segundos por lista).
- **Deriva y salud operacional (drift):** evolución de la confianza promedio, aumento de ítems marcados en ámbar («Revisar») y tasa de errores/timeouts del servidor de IA.

## 3. Criterios de re-entrenamiento y recalibración
Al usar modelos preentrenados locales + embeddings semánticos, el mantenimiento se ejecuta mediante **recalibración y actualización controlada** ante estos gatillos:
1. **Cambio en el catálogo (`catalogo.csv`):** regeneración automática de la matriz de embeddings en caché al detectar nuevos o distintos SKUs.
2. **Caída de acierto bajo 85% o correcciones > 20% en 2 semanas:** revisión de errores frecuentes en `cotizaciones` y `logs_detecciones`, ajuste del `UMBRAL` de confianza (`0.70`), ampliación de sinónimos chilenos en el prompt de `ia.py` y nueva corrida de `python evaluar.py`.
3. **Deriva de escritura o catálogo > 1.000 productos:** evaluación de un modelo multimodal o de embeddings superior en LM Studio (o fine-tuning LoRA sobre listas anonimizadas con consentimiento) validando siempre que supere al modelo vigente en los 30+ casos de `pruebas/casos_prueba.json` antes de pasar a producción.

## 4. Roles técnicos que sostienen la solución
| Rol | Responsabilidad principal en Cotiza Fastly |
| :--- | :--- |
| **Ingeniero de Datos** | Limpieza, normalización y versionado de `catalogo.csv`, mantención del dataset etiquetado (`casos_prueba.json`) y cumplimiento de retención/privacidad (Ley 21.719). |
| **Ingeniero de ML / IA** | Selección y benchmark de modelos multimodales/embeddings en LM Studio, diseño del prompt, calibración del umbral (`UMBRAL`) y ejecución de `evaluar.py`. |
| **Desarrollador Full-Stack** | Mantención de FastAPI (`main.py`), persistencia SQLite/PostgreSQL e interfaz React responsive (Revisión, Catálogo, Historial, Métricas). |
| **DevOps / MLOps** | Despliegue en servidor local o nube con HTTPS, respaldos de base de datos, monitoreo de latencia/errores (`logs_detecciones`) y control de versiones en Git. |
| **Dueño / Vendedor (Negocio)** | Validación diaria de sugerencias en mostrador (human-in-the-loop), reporte de nuevos modismos y actualización periódica de precios del catálogo. |
