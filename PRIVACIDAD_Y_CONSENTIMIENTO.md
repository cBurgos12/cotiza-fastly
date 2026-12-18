# Declaración de Consentimiento y Resguardo de Datos (Ley 21.719)

En coherencia con el Preinforme de la Evaluación Sumativa 3, **Cotiza Fastly** aplica las siguientes medidas de privacidad y protección de datos personales:

1. **Consentimiento explícito:** No se utilizan fotografías ni listas reales de terceros sin autorización previa. En la pantalla de carga de imagen existe una casilla obligatoria de verificación de consentimiento antes de procesar la foto.
2. **Minimización de datos:** Se instruye tapar o eliminar nombres, teléfonos, RUT o direcciones de terceros antes de fotografiar la lista. En el flujo de pruebas solo se emplean listas escritas por el equipo con su consentimiento y un catálogo de práctica.
3. **Procesamiento local (sin entrenamiento externo):** La lectura multimodal (`Qwen2.5-VL-7B-Instruct`) y los embeddings (`nomic-embed-text-v2-moe`) corren localmente en **LM Studio** (`localhost:1234`), por lo que las fotos no salen del equipo ni se usan para entrenar modelos de terceros.
4. **Retención limitada y acceso restringido:** Las imágenes redimensionadas en `uploads/` se eliminan automáticamente al cumplir **30 días** (`purgar_fotos(dias=30)`), las contraseñas se almacenan con hash seguro `PBKDF2-SHA256` + sal y el despliegue en red externa debe realizarse detrás de HTTPS.
