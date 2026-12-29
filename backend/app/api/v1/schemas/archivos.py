from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ArchivoSubidoOut(BaseModel):
    id: str
    nombre_original: str
    mime: str
    tamano_bytes: int
    storage_key: str
    url_descarga_firmada: str
    expira_en: datetime


class UrlDescargaFirmadaOut(BaseModel):
    id: str
    url_descarga_firmada: str
    expira_en: datetime


class AdjuntoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    calculo_id: int
    tipo: str
    categoria: str
    nombre_original: str
    mime: str
    tamano_bytes: int
    subido_en: datetime


class AdjuntoSubidoOut(AdjuntoOut):
    url_descarga_firmada: str
    expira_en: datetime
