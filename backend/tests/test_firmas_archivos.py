import pytest

from app.domain.almacenamiento import TipoMimeNoPermitidoError, validar_archivo


@pytest.mark.parametrize(
    ("nombre", "mime", "contenido"),
    [
        ("documento.pdf", "application/pdf", b"%PDF-1.7\n"),
        ("plano.dwg", "image/vnd.dwg", b"AC10"),
        ("plano.dxf", "image/vnd.dxf", b" \r\n 0\r\nSECTION\r\n"),
    ],
)
def test_acepta_firmas_validas(nombre, mime, contenido):
    assert validar_archivo(
        nombre_original=nombre,
        contenido=contenido,
        mime=mime,
        max_bytes=1024,
        mime_permitidos=[mime],
    ) == (mime, len(contenido))


@pytest.mark.parametrize(
    ("nombre", "mime", "contenido"),
    [
        ("documento.pdf", "application/pdf", b"MZ\x90\x00exe"),
        ("documento.pdf", "application/pdf", b"texto plano"),
        ("plano.dwg", "image/vnd.dwg", b"no es dwg"),
        ("plano.dxf", "image/vnd.dxf", b"garbage\n0\nSECTION"),
    ],
)
def test_rechaza_firma_que_no_coincide_con_el_mime(nombre, mime, contenido):
    with pytest.raises(TipoMimeNoPermitidoError, match="no coincide"):
        validar_archivo(
            nombre_original=nombre,
            contenido=contenido,
            mime=mime,
            max_bytes=1024,
            mime_permitidos=[mime],
        )
