# Contributing · Cómo colaborar

## English

Bug reports and pull requests are welcome, in English or Spanish.

**Reporting a bug:** include version, operating system, the options used, what you expected and what happened, and the relevant log lines. Remove personal paths.

**Never attach or commit commercial fonts**, or any font whose license does not allow redistribution. Tests must build their own fonts (see `make_font` in the tests).

**Pull requests:**

1. `python -m venv .venv`, then `python -m pip install -e ".[build]"` inside it.
2. Keep changes focused. File safety comes first: preview must not write, nothing may be overwritten, and every applied operation must be reversible through the manifest.
3. Add or update tests and run `python -m unittest discover -v` (`QT_QPA_PLATFORM=offscreen` without a display).
4. For packaging changes, run `python tools/build_windows.py` and `python tools/smoke_windows.py`.
5. Update the README and CHANGELOG in both languages when behaviour changes.

Contributions are accepted under the MIT license.

## Español

Se reciben reportes de errores y pull requests, en castellano o inglés.

**Para reportar un error:** indicá versión, sistema operativo, opciones usadas, qué esperabas y qué pasó, y las líneas del log que correspondan. Quitá las rutas personales.

**Nunca adjuntes ni subas fuentes comerciales**, ni fuentes cuya licencia no permita redistribuirlas. Las pruebas tienen que generar sus propias fuentes (ver `make_font` en los tests).

**Pull requests:**

1. `python -m venv .venv` y, dentro, `python -m pip install -e ".[build]"`.
2. Cambios acotados. Primero la seguridad de los archivos: la vista previa no escribe, nada se sobrescribe y toda operación aplicada debe poder revertirse con el registro.
3. Agregá o actualizá pruebas y corré `python -m unittest discover -v` (`QT_QPA_PLATFORM=offscreen` sin pantalla).
4. Si tocás el empaquetado, corré `python tools/build_windows.py` y `python tools/smoke_windows.py`.
5. Si cambia el comportamiento, actualizá README y CHANGELOG en los dos idiomas.

Los aportes se aceptan bajo la licencia MIT.
