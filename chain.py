"""
chain.py
--------
Cadena LCEL para el pipeline de extraccion de entidades tecnicas.
 
Flujo:  prompt | model.with_structured_output(EntidadTecnica)
Resiliencia: la cadena completa se envuelve con `.with_retry()`, que
reintenta automaticamente si el LLM devuelve un JSON mal formado /
incompleto (ValidationError de Pydantic, OutputParserException, etc.)
o si hay un error transitorio de red / rate limit.
 
Soporta OpenAI o Anthropic o Gemini segun la variable de entorno 
LLM_PROVIDER, para reutilizar la logica de conexion que ya vieron en 
el Modulo 1.
"""

import logging
import os

from dotenv import load_dotenv
from langchain_core.exceptions import OutputParserException
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import RunnableSerializable
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from schemas import EntidadTecnica

load_dotenv()

# ---------------------------------------------------------------------------
# Logging: queremos ver claramente cuando la cadena reintenta o falla.
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

logger = logging.getLogger("validated_entity_pipeline")

# ---------------------------------------------------------------------------
# 1. Modelo (reutilizando la logica de conexion del Modulo 1)
# ---------------------------------------------------------------------------
def get_model():
    provider = os.getenv("LLM_PROVIDER", "openai").lower()
 
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
 
        model_name = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
        logger.info("Usando Anthropic - modelo=%s", model_name)
        return ChatAnthropic(model=model_name, temperature=0)
 
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI
 
        model_name = os.getenv("LLM_MODEL", "gemini-3.5-flash")
        logger.info("Usando Gemini - modelo=%s", model_name)
        return ChatGoogleGenerativeAI(model=model_name, temperature=0)
 
    if provider == "openai":
        from langchain_openai import ChatOpenAI
 
        model_name = os.getenv("LLM_MODEL", "gpt-4o")
        logger.info("Usando OpenAI - modelo=%s", model_name)
        return ChatOpenAI(model=model_name, temperature=0)
 
    raise ValueError(
        f"LLM_PROVIDER='{provider}' no soportado. "
        "Usa 'openai', 'anthropic' o 'gemini'."
    )

# ---------------------------------------------------------------------------
# 2. Prompt modular (nada de f-strings sueltas: todo vive en ChatPromptTemplate)
# ---------------------------------------------------------------------------
prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "Sos un analista tecnico senior. Tu tarea es leer un parrafo "
            "de texto sin procesar (puede ser una descripcion de "
            "arquitectura de software, un log de error, o un reporte de "
            "incidente) y extraer informacion tecnica estructurada.\n\n"
            "Reglas:\n"
            "- Identifica TODAS las tecnologias, frameworks, lenguajes o "
            "servicios mencionados o claramente implicados.\n"
            "- Si no hay ninguna tecnologia explicita, inferi la mas "
            "probable segun el contexto; si es imposible, usa "
            "['No especificado'].\n"
            "- Asigná el nivel de criticidad de forma conservadora: "
            "'alta' solo si hay una falla activa, perdida de datos o "
            "impacto directo en produccion.\n"
            "- El resumen_tecnico debe ser en español, 1-2 oraciones, "
            "concreto y sin relleno.",
        ),
        (
            "human",
            "Texto a analizar:\n\n{texto}\n\n"
            "Formato de instrucciones adicionales: {formato_instrucciones}",
        ),
    ]
)

FORMATO_INSTRUCCIONES = (
    "Devolve unicamente los campos tecnologias (lista no vacia), "
    "nivel_de_criticidad (baja/media/alta) y resumen_tecnico (string)."
)

# Valores de "corte por tokens" según proveedor: OpenAI, Anthropic, Gemini
FINISH_REASONS_INCOMPLETO = {"length", "max_tokens", "MAX_TOKENS"}

def _validar_respuesta_completa(resultado_raw: dict) -> EntidadTecnica:
    """
    Se ejecuta despues de with_structured_output(..., include_raw=True).
    Chequea el finish_reason antes de confiar en el objeto parseado.
    """
    raw = resultado_raw["raw"]
    parsed = resultado_raw["parsed"]
    parsing_error = resultado_raw["parsing_error"]

    finish_reason = (
        raw.response_metadata.get("finish_reason")
        or raw.response_metadata.get("stop_reason")
    )

    if finish_reason in FINISH_REASONS_INCOMPLETO:
        logger.warning(
            "Respuesta cortada por limite de tokens (finish_reason=%s). "
            "Se descarta y se reintenta.",
            finish_reason,
        )
        raise OutputParserException(
            f"Respuesta incompleta del LLM (finish_reason={finish_reason})."
        )

    if parsing_error is not None or parsed is None:
        raise OutputParserException(
            f"No se pudo parsear la respuesta del LLM: {parsing_error}"
        )

    return parsed

# ---------------------------------------------------------------------------
# 3. Cadena LCEL: prompt | model.with_structured_output(Schema)
# ---------------------------------------------------------------------------
def build_chain() -> RunnableSerializable:
    model = get_model()
    structured_model = model.with_structured_output(EntidadTecnica, include_raw=True)
 
    base_chain = prompt | structured_model | RunnableLambda(_validar_respuesta_completa)

    # ------------------------------------------------------------------
    # 4. Resiliencia: reintento automatico ante:
    #    - ValidationError / OutputParserException -> JSON mal formado
    #      o incompleto (ej. el LLM corto la respuesta por tokens y el
    #      objeto no matchea el schema).
    #    - Errores transitorios (red, rate limit) que levanta el SDK.
    #    Backoff exponencial + jitter para no saturar al proveedor.
    # ------------------------------------------------------------------
    resilient_chain = base_chain.with_retry(
        retry_if_exception_type=(ValidationError, OutputParserException, ValueError),
        wait_exponential_jitter=True,
        stop_after_attempt=3,
    )

    return resilient_chain

 
chain = build_chain()

# ---------------------------------------------------------------------------
# 5. Funcion asincrona de entrada al pipeline
# ---------------------------------------------------------------------------
async def process_text(text: str) -> EntidadTecnica:

    try:
        resultado = await chain.ainvoke(
            {"texto": text, "formato_instrucciones": FORMATO_INSTRUCCIONES}
        )
    except (ValidationError, OutputParserException) as exc:
        logger.error(
            "El pipeline agoto los reintentos sin obtener un JSON valido: %s",
            exc,
        )
        raise
    except Exception:
        logger.exception("Error inesperado ejecutando la cadena")
        raise
 
    logger.info(
        "Extraccion OK -> criticidad=%s | tecnologias=%s",
        resultado.nivel_de_criticidad.value,
        resultado.tecnologias,
    )
    return resultado
