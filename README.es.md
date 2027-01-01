<p align="center">
  <img src="aoni_font_renamer/gui/assets/aoni-font-renamer.svg" width="112" alt="Icono de Aoni Font Renamer">
</p>

<h1 align="center">Aoni Font Renamer</h1>

<p align="center">
  Poné orden en una carpeta llena de fuentes: nombres claros tomados de los datos de cada archivo,<br>
  duplicados exactos afuera y vista previa antes de cambiar nada.
</p>

<p align="center">
  <a href="README.md">English</a> · <b>Español</b> ·
  <a href="https://ideaworks.com.ar/software/aoni-font-renamer/">Ficha del programa</a>
</p>

> **Estado: 0.5.0 Beta 2.** Lista para probar. Mientras tanto, guardá una copia de tu colección y leé antes los [Límites](#límites).

![Vista previa de la app para Windows: nombre actual y propuesto antes de aplicar](docs/images/gui-preview-es.png)

## Qué hace

`descarga (3).ttf` pasa a llamarse `Liberation Sans Bold Italic.ttf`, porque el nombre se lee desde adentro de la fuente.

- **Primero la vista previa.** Nada cambia hasta que aplicás.
- Renombra **TTF, OTF, WOFF y WOFF2**, y extrae las fuentes de colecciones **TTC / OTC** (la colección se conserva).
- Elimina solo copias **idénticas byte por byte**, entre todas las carpetas que indiques.
- Nunca sobrescribe: fuentes distintas con el mismo nombre reciben un sufijo descriptivo.
- Translitera nombres no latinos como `Transliteración [Original]`.
- Opcionalmente limpia los nombres internos (el original queda en `BAK`).
- Opcionalmente mueve archivos vacíos o no reconocidos a `DESCARTADOS`.
- **Deshacer** con verificación SHA-256, también después de cerrar la app o de una ejecución interrumpida.
- Funciona sin conexión: no envía fuentes, logs ni datos de uso.

## Instalación

### App para Windows (no necesita Python)

Descargá `AoniFontRenamer-<versión>-windows-x64.zip` desde [Releases](https://github.com/jabrugger/aoni-font-renamer/releases), extraé **la carpeta completa** y ejecutá `AoniFontRenamer.exe`.

Los ejecutables no tienen firma digital, así que Windows SmartScreen puede avisarte la primera vez.

### Línea de comandos (Python 3.12 o superior)

Instalá el wheel desde [Releases](https://github.com/jabrugger/aoni-font-renamer/releases), o desde un clon:

```console
python -m pip install .
```

Para la app de escritorio usá el ZIP de arriba. El wheel también la incluye (instalá el extra `gui` y ejecutá `aoni-font-renamer-gui`; en ese caso guarda `logs/` junto al paquete instalado). Para ejecutarla desde un clon:

```console
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[gui]"
.venv\Scripts\python launch_gui.py
```

## Uso de la app

1. **Elegir carpeta** (o arrastrala a la ventana). *Incluir subcarpetas* viene activado.
2. Marcá las opciones y tocá **Vista previa**.
3. Revisá la pestaña **Resultados**: buscá, filtrá, mirá el detalle de cada cambio o exportá a CSV / JSON.
4. Tocá **Aplicar cambios** y confirmá.
5. Si algo no es lo que esperabas, tocá **Deshacer último**. Sigue disponible al volver a abrir la app.

La interfaz está en castellano e inglés. Los logs se guardan en `logs/`, junto al ejecutable.

## Uso desde la línea de comandos

```console
aoni-font-renamer "C:\Fuentes"                                    # vista previa
aoni-font-renamer "C:\Fuentes" --apply --manifest corrida.json    # aplica y guarda el registro para deshacer
aoni-font-renamer --undo corrida.json                             # vista previa de la reversión
aoni-font-renamer --undo corrida.json --apply                     # deshace
```

También funciona con `python -m aoni_font_renamer`.

| Opción | Efecto |
| --- | --- |
| `--apply` | Aplica los cambios. Sin esto solo muestra la vista previa. |
| `--dry-run` | Vista previa explícita; no se combina con `--apply`. |
| `--manifest RUTA` | Registra lo aplicado para poder deshacerlo. **Sin esto no hay deshacer.** |
| `--undo RUTA` | Revierte una ejecución registrada (vista previa salvo con `--apply`). |
| `--keep-duplicates` | Conserva las copias idénticas, con nombres distintos. |
| `--no-recursive` | No entra en subcarpetas. |
| `--no-transliterate` | Usa solo el nombre interno original. |
| `--normalize-internal` | Limpia los nombres internos; los originales van a `BAK`. |
| `--quarantine-invalid` | Mueve archivos vacíos o no reconocidos a `DESCARTADOS`. |
| `--log [RUTA]` | Escribe además un log UTF-8. |

## Límites

- **El borrado de duplicados es definitivo** (no van a la Papelera). Solo se recuperan con el registro de deshacer, mientras la copia conservada no haya cambiado.
- Cada operación se escribe en el registro para deshacer **antes** de hacerse, así que una ejecución interrumpida se puede revertir. Una ejecución cortada puede dejar algún archivo `.aoni-tmp-*`, que se puede borrar.
- En la app, **Deshacer último** cubre solo la última ejecución. Se busca en `logs/manifests/`, dentro de la carpeta de logs elegida. Los registros anteriores quedan ahí y se pueden usar con `worker\AoniFontRenamerWorker.exe --undo <archivo> --apply`.
- Un registro borrado, o guardado en una unidad que ya no está disponible, no se puede usar.
- Dentro de la carpeta elegida se omite lo que esté en una carpeta llamada `BAK` o `DESCARTADOS`, o cuyo nombre empiece con punto. Los nombres de las carpetas superiores a la elegida no importan.
- Los enlaces simbólicos se omiten. Solo se detectan duplicados idénticos byte por byte.
- No instala, activa, convierte ni dibuja fuentes. Usalo sobre tus carpetas de colección, no sobre la carpeta de fuentes del sistema.
- La app empaquetada es solo para Windows x64. La línea de comandos se prueba en Windows y Linux; macOS no está probado.

## Cómo se eligen los nombres

- Se prefieren los nombres internos válidos en el idioma original; los registros de Windows en inglés pesan más que los antiguos de Macintosh.
- Los caracteres que Windows no admite pasan a `-`; se protegen los nombres reservados y se quita el `☞` inicial.
- Mismo nombre y contenido distinto: hasta dos datos descriptivos (estilo, versión, fabricante, peso, ancho…), después un prefijo SHA-256 y por último un número.
- Los nombres se limitan a 180 unidades UTF-16 y 235 bytes UTF-8 antes de la extensión.
- Las fuentes dañadas pero reconocibles se dejan intactas para que las revises.
- Se conservan las fechas originales de modificación y creación.

Con `--normalize-internal` se limpian familia, estilo y nombre completo (relleno, caracteres de control, `☞`), se quitan las firmas `DSIG` que la edición invalida, el resultado se vuelve a leer antes de reemplazar el archivo y no se edita si una tabla dañada pudiera hacer perder datos.

## Desarrollo

```console
python -m pip install -e ".[build]"
python -m unittest discover -v          # con QT_QPA_PLATFORM=offscreen si no hay pantalla
python tools/build_windows.py
python tools/smoke_windows.py
```

Las pruebas generan sus propias fuentes descartables; el repositorio no guarda archivos de fuentes. Ver [CONTRIBUTING](CONTRIBUTING.md), [SECURITY](SECURITY.md), [CHANGELOG](CHANGELOG.es.md) y [VERSIONING](VERSIONING.md).

## Licencia

[MIT](LICENSE). El motor deriva de trabajo con licencia MIT de Jay Soren / Futuremotion (`font-rename-fm`) y Wu Haotian ([`whtsky/font-rename`](https://github.com/whtsky/font-rename)). El paquete de Windows incluye Qt / PySide6 bajo LGPL y otros componentes detallados en [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES.md).

Hecho por Jorge Andrés Brugger · [ideaworks](https://ideaworks.com.ar/)
