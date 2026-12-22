import io

import qrcode
from qrcode.image.pure import PyPNGImage


def png(data: str) -> bytes:
    buf = io.BytesIO()
    qrcode.make(data, image_factory=PyPNGImage, box_size=8, border=2).save(buf)
    return buf.getvalue()
