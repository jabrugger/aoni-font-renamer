"""Generate the repository's original typographic icon at Windows sizes."""
from pathlib import Path
from PySide6.QtCore import QByteArray, QBuffer, QIODevice
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
import struct

ROOT = Path(__file__).resolve().parents[1]
svg = b'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
<rect x="4" y="4" width="248" height="248" rx="48" fill="#171c23"/>
<rect x="20" y="20" width="216" height="216" rx="34" fill="none" stroke="#e2b97b" stroke-width="5"/>
<path fill-rule="evenodd" d="M114 54H142L188 178H204V200H150V178H162L155 160H101L94 178H106V200H52V178H68ZM128 86L108 140H148Z" fill="#e2b97b"/>
</svg>'''
assets = ROOT/'aoni_font_renamer'/'gui'/'assets'
assets.mkdir(exist_ok=True)
(assets/'aoni-font-renamer.svg').write_bytes(svg)
renderer = QSvgRenderer(QByteArray(svg))
images = []
for size in (16, 24, 32, 48, 64, 128, 256):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(0)
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, 'PNG')
    images.append((size, bytes(buffer.data())))
offset = 6 + 16 * len(images)
header = struct.pack('<HHH', 0, 1, len(images))
entries = []
for size, data in images:
    entries.append(struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
    offset += len(data)
(assets/'aoni-font-renamer.ico').write_bytes(header + b''.join(entries) + b''.join(data for _, data in images))
