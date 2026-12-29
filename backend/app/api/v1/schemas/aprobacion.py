from pydantic import BaseModel


class AprobacionOut(BaseModel):
    calculo_id: int
    estado: str
    estimacion_id: int  # la estimación original que quedó como definitiva


class TransicionOut(BaseModel):
    calculo_id: int
    estado: str
