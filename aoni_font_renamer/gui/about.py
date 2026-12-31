"""About dialog: identity, version, license and third-party notices."""
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from .. import __display_version__

WEBSITE = 'https://ideaworks.com.ar/software/aoni-font-renamer/'

TEXT = {
    'es': {
        'title': 'Acerca de Aoni Font Renamer',
        'version': 'Versión {version}',
        'license': 'Licencia MIT. Parte del motor proviene de trabajo MIT de Futuremotion y Wu Haotian.',
        'qt': 'Usa Qt, PySide6 y Shiboken, © The Qt Company Ltd. y colaboradores, bajo GNU LGPL 3.0. '
              'Las copias de la LGPL y la GPL están en «Textos de licencias».',
        'project_license': 'Licencia MIT',
        'notices': 'Avisos de terceros',
        'texts': 'Textos de licencias',
    },
    'en': {
        'title': 'About Aoni Font Renamer',
        'version': 'Version {version}',
        'license': 'MIT License. Part of the engine comes from MIT work by Futuremotion and Wu Haotian.',
        'qt': 'Uses Qt, PySide6 and Shiboken, © The Qt Company Ltd. and contributors, under the GNU LGPL 3.0. '
              'Copies of the LGPL and GPL are under “License texts”.',
        'project_license': 'MIT License',
        'notices': 'Third-party notices',
        'texts': 'License texts',
    },
}


def document_root():
    """Folder holding LICENSE and the notices: beside the EXE, or the source checkout."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def license_texts_folder():
    # The Windows build copies them to licenses/; the source tree keeps third_party_licenses/.
    name = 'licenses' if getattr(sys, 'frozen', False) else 'third_party_licenses'
    return document_root() / name


class DocumentDialog(QDialog):
    def __init__(self, path, title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setFont(QFont('Consolas', 10))
        self.text.setPlainText(path.read_text(encoding='utf-8'))
        layout.addWidget(self.text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class AboutDialog(QDialog):
    def __init__(self, language, parent=None):
        super().__init__(parent)
        self.strings = TEXT[language]
        self.setWindowTitle(self.strings['title'])
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(10)

        name = QLabel('Aoni Font Renamer')
        name.setObjectName('title')
        layout.addWidget(name)
        self.version = self._text(layout, self.strings['version'].format(version=__display_version__))
        self.author = self._text(layout, 'Jorge Andrés Brugger · ideaworks')
        self.website = self._text(layout, f'<a href="{WEBSITE}" style="color:#e2b97b">{WEBSITE}</a>')
        self.website.setTextFormat(Qt.TextFormat.RichText)
        self.website.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse |
                                             Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.website.setOpenExternalLinks(True)
        self.license = self._text(layout, self.strings['license'])
        self.qt_notice = self._text(layout, self.strings['qt'])

        # A plain "pip install" ships none of these files, so their buttons stay disabled.
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.license_button = self._document_button(buttons, 'project_license', document_root() / 'LICENSE')
        self.notices_button = self._document_button(buttons, 'notices', document_root() / 'THIRD_PARTY_NOTICES.md')
        self.texts_button = QPushButton(self.strings['texts'])
        self.texts_button.setEnabled(license_texts_folder().is_dir())
        self.texts_button.clicked.connect(self._open_license_texts)
        buttons.addButton(self.texts_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _text(self, layout, value):
        label = QLabel(value)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def _document_button(self, buttons, key, path):
        button = QPushButton(self.strings[key])
        button.setEnabled(path.is_file())
        button.clicked.connect(lambda: DocumentDialog(path, self.strings[key], self).exec())
        buttons.addButton(button, QDialogButtonBox.ButtonRole.ActionRole)
        return button

    def _open_license_texts(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(license_texts_folder())))
