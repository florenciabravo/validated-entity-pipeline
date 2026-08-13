"""
schemas.py
----------
Contrato de datos del pipeline de extracción de entidades técnicas.
 
Define el esquema Pydantic que el LLM está obligado a respetar cuando
usamos `model.with_structured_output(EntidadTecnica)` en chain.py.
 
Validaciones que aplicamos, además del tipado:
- `tecnologias`: no puede ser una lista vacía (si el LLM no detecta
  ninguna tecnología, tiene que decirlo explícitamente con un
  placeholder, no devolver `[]`).
- `resumen_tecnico`: longitud mínima, para evitar resúmenes vacíos
  o de una sola palabra que no aportan nada.
- `nivel_de_criticidad`: restringido a un Enum (baja/media/alta), así
  evitamos que el modelo invente valores tipo "critica" o "medium".
"""

from enum import Enum
from typing import List

from pydantic import BaseModel, Field, field_validator

class NivelCriticidad(str, Enum):
    """Nivel de criticidad técnica detectado en el texto de entrada."""
    BAJA = "baja"
    MEDIA = "media"
    ALTA = "alta"

class EntidadTecnica(BaseModel):
    """Objeto validado que devuelve el pipeline a partir de un parrafo de texto sin procesar."""
    tecnologias: List[str] = Field(
        ...,
        description=(
            "Lista de tecnologias, frameworks, lenguajes o servicios "
            "mencionados o inferidos en el texto (ej. FastAPI, Redis, "
            "PostgreSQL). Nunca debe estar vacía."
        ),
        min_length=1,
    )

    nivel_de_criticidad: NivelCriticidad = Field(
        ...,
        description=(
            "Nivel de criticidad del problema o arquitectura descripta: "
            "'baja' (informativo, sin impacto), 'media' (degradacion "
            "parcial o riesgo latente) o 'alta' (falla activa, cuello "
            "de botella o riesgo de caida del sistema)."
        ),
    )

    resumen_tecnico: str = Field(
        ...,
        description=(
            "Resumen tecnico de 1 a 2 oraciones, en español, que explique "
            "que esta pasando y por que importa (causa/efecto si aplica)."
        ),
        min_length=15,
    )

    @field_validator("resumen_tecnico")
    @classmethod
    def resumen_no_trivial(cls, value: str) -> str:
        value = value.strip()
        if len(value.split()) < 3:
            raise ValueError(
                "El resumen_tecnico es demasiado corto para ser util."
            )
        return value
