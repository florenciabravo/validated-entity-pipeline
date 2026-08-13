# Pipeline de Extracción de Entidades Técnicas
 
Pipeline de extracción de entidades técnicas construido con **LangChain
Expression Language (LCEL)**. Recibe un párrafo de texto sin procesar
(descripción de arquitectura, log de error, reporte de incidente) y
devuelve un objeto **validado con Pydantic**, usando salida estructurada
del LLM y reintentos automáticos ante JSON mal formado o incompleto.

## Arquitectura del pipeline
 
```
texto crudo
    │
    ▼
ChatPromptTemplate  (definido como variable global en chain.py)
    │
    ▼
model.with_structured_output(EntidadTecnica, include_raw=True)
    │
    ▼
chequeo de finish_reason + parsing_error
    │
    ▼
.with_retry()  (hasta 3 intentos, backoff exponencial + jitter)
    │
    ▼
EntidadTecnica (objeto validado)
```
 
## Estructura del repo validated-entity-pipeline
 
```
validated-entity-pipeline/
├── schemas.py          # Modelo Pydantic (contrato de datos)
├── chain.py            # Prompt + cadena LCEL + resiliencia
├── test_pipeline.py    # Mini-script de prueba asíncrono
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Requisitos
 
```bash
pip install -r requirements.txt
```
 
Nota: `requirements.txt` incluye los SDK de los tres proveedores soportados
(OpenAI, Anthropic, Gemini). Solo necesitás la API key del que vayas a usar,
según `LLM_PROVIDER` en tu `.env`.

## Configuración
 
Copiar `.env.example` a `.env` y completar con tus credenciales:
 
```env
LLM_PROVIDER=gemini        # openai | anthropic | gemini
LLM_MODEL=gemini-3.5-flash # opcional, cada proveedor tiene su default
 
# y la API key correspondiente al proveedor elegido, ej:
GEMINI_API_KEY=...
# OPENAI_API_KEY=...
# ANTHROPIC_API_KEY=...
```

## Esquema de salida (`schemas.py`)
 
```python
class NivelCriticidad(str, Enum):
    BAJA = "baja"
    MEDIA = "media"
    ALTA = "alta"
 
class EntidadTecnica(BaseModel):
    tecnologias: List[str]          # min_length=1, nunca vacía
    nivel_de_criticidad: NivelCriticidad
    resumen_tecnico: str            # min_length=15, mínimo 3 palabras
```
 
**Validaciones aplicadas:**
 
- `tecnologias`: no puede quedar vacía. Si el LLM no detecta ninguna tecnología,
  debe devolver explícitamente `["No especificado"]`.
- `nivel_de_criticidad`: restringido al Enum `baja | media | alta` (evita que el
  modelo invente valores como `"critica"` o `"medium"`).
- `resumen_tecnico`: longitud mínima y al menos 3 palabras, para evitar resúmenes
  vacíos o triviales.

## Lógica de resiliencia
 
La cadena completa está envuelta con `.with_retry()`:
 
- **Hasta 3 intentos** (`stop_after_attempt=3`).
- **Backoff exponencial con jitter** entre reintentos, para no saturar al proveedor.
- Se reintenta ante:
  - `ValidationError` (Pydantic) — el JSON no matchea el schema.
  - `OutputParserException` — el LLM devolvió una respuesta incompleta o
    mal formada, **incluyendo el caso en que la respuesta se cortó por
    límite de tokens** (chequeo explícito de `finish_reason` / `stop_reason`
    antes de confiar en el objeto parseado).
  - `ValueError` — errores transitorios varios.

## Correr el script de prueba
 
```bash
python test_pipeline.py
```
 
El script corre 3 casos:
 
1. **Log de error** (caso típico, se espera criticidad alta).
2. **Descripción de arquitectura** sin incidentes (criticidad baja/media).
3. **Texto ambiguo** (prueba de estrés, para ver cómo se comporta el pipeline
   con poca información técnica explícita).

## Ejemplo de salida
 
Dado el siguiente texto de entrada:
 
> "2026-08-10 03:14:02 ERROR api-gateway: timeout conectando a PostgreSQL
> después de 30s. El pool de conexiones está agotado (100/100 en uso). El
> servicio FastAPI empezó a devolver 503 a los clientes. Redis sigue
> respondiendo normal como caché de sesiones."
 
El pipeline devuelve:
 
```json
{
  "tecnologias": ["PostgreSQL", "FastAPI", "Redis"],
  "nivel_de_criticidad": "alta",
  "resumen_tecnico": "El servicio FastAPI está devolviendo errores 503 debido al agotamiento del pool de conexiones con PostgreSQL, lo que genera timeouts en el API Gateway."
}
```
 
Para el caso ambiguo ("el sistema anduvo raro, algunos usuarios se quejaron..."),
sin tecnología explícita mencionada, el pipeline responde de forma conservadora:
 
```json
{
  "tecnologias": ["No especificado"],
  "nivel_de_criticidad": "baja",
  "resumen_tecnico": "Se reportó una degradación temporal en el tiempo de carga de la aplicación que afectó a algunos usuarios. El comportamiento se normalizó automáticamente sin que se haya identificado aún la causa raíz."
}
```

## Notas de diseño
 
- **Sin f-strings sueltas**: todo el prompt vive en un `ChatPromptTemplate`
  modular (variables `{texto}` y `{formato_instrucciones}`), no hay strings
  hardcodeados dentro de la cadena.
- **`.with_structured_output()`** en vez de `PydanticOutputParser` manual,
  siguiendo la recomendación de LangChain para OpenAI/Anthropic/Gemini.
- **Proveedor intercambiable**: cambiar de OpenAI a Anthropic o Gemini es
  cuestión de modificar `LLM_PROVIDER` en el `.env`, sin tocar código.
