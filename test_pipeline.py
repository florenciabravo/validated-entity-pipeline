"""
test_pipeline.py
-----------------
Mini-script de prueba asincrono para el pipeline de extraccion de
entidades tecnicas.

Corre 3 casos:
  1. Un log de error tipico (caso "feliz", deberia dar criticidad alta).
  2. Una descripcion de arquitectura sin incidentes (criticidad baja/media).
  3. Un texto ambiguo / con poca info tecnica (prueba de estres, para
     ver si el validador dispara excepciones o si el modelo/reintento
     se recupera igual).

Uso:
    python test_pipeline.py
"""

import asyncio

from pydantic import ValidationError

from chain import process_text

CASOS_DE_PRUEBA = [
    (
        "Log de error (caso tipico)",
        "2026-08-10 03:14:02 ERROR api-gateway: timeout conectando a "
        "PostgreSQL despues de 30s. El pool de conexiones esta agotado "
        "(100/100 en uso). El servicio FastAPI empezo a devolver 503 a "
        "los clientes. Redis sigue respondiendo normal como cache de "
        "sesiones. Se recomienda escalar el pool o revisar queries lentas.",
    ),
    (
        "Descripcion de arquitectura (sin incidente)",
        "Nuestro backend esta construido con FastAPI y expone una API "
        "REST consumida por un frontend en React. Usamos PostgreSQL "
        "como base de datos principal y Redis para cachear respuestas "
        "frecuentes. El despliegue es en Docker sobre Kubernetes, con "
        "CI/CD via GitHub Actions.",
    ),
    (
        "Texto ambiguo (prueba de estres)",
        "Ayer el sistema anduvo raro, algunos usuarios se quejaron de "
        "que la app tardaba en cargar y despues volvio a la normalidad "
        "sola. No quedo claro que lo causo.",
    ),
]

async def main() -> None:
    for titulo, texto in CASOS_DE_PRUEBA:
        print("\n")
        print("======================================================================")
        print(f"CASO: {titulo}")
        print("======================================================================")
        try:
            resultado = await process_text(texto)
            print(resultado.model_dump_json(indent=2))
        except ValidationError as exc:
            print(f"[VALIDACION FALLIDA tras reintentos] {exc}")
        except Exception as exc: 
            print(f"[ERROR INESPERADO] {type(exc).__name__}: {exc}")

if __name__ == "__main__":
    asyncio.run(main())