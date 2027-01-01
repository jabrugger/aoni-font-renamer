# Cambios

[English](CHANGELOG.md)

## 0.5.0 Beta 2

- El registro para deshacer se escribe antes de cada operación y no al final, así que una ejecución interrumpida o cerrada a la fuerza se puede revertir. Ahora es un diario JSON Lines; los registros de 0.5.0 Beta 1 siguen sirviendo con `--undo`.
- Deshacer se puede volver a ejecutar si se interrumpe, y omite las operaciones que no llegaron a hacerse.
- **Deshacer último** se ofrece también al reabrir la app, y la confirmación muestra fecha, carpeta y cantidad de operaciones.
- Una carpeta superior a la elegida llamada `BAK`, `DESCARTADOS` o que empiece con punto ya no hace que se omita todo.
- El wheel instalado incluye los archivos de la interfaz, ahora en `aoni_font_renamer/gui/assets/`.
- El panel de detalle de Resultados ya no repite el bloque del archivo seleccionado.

## 0.5.0 Beta 1

Primera versión de Aoni Font Renamer como proyecto independiente: reúne el motor `font-rename-neo` y la interfaz de Windows `font-rename-neo-gui`.

### Novedades

- Renombrado, deduplicado exacto y limpieza opcional de nombres internos también para WOFF y WOFF2.
- Registro de cada ejecución (`--manifest`) y reversión verificada con SHA-256 (`--undo`, botón **Deshacer último**).
- Opción `--quarantine-invalid` / **Mover archivos no válidos** y opción `--no-recursive`.
- Interfaz: pestañas Actividad / Resultados, progreso real, arrastrar carpetas, filtros por acción y estado, menú contextual, exportación a CSV / JSON y diálogo **Acerca de**.
- Icono nuevo.

### Correcciones

- El paquete de Windows ya no incluye componentes de Qt sin uso, entre ellos Qt Virtual Keyboard, que no se ofrece bajo LGPL.
- Se agregó el aviso de autoría de Wu Haotian (`whtsky/font-rename`).
- El mensaje de confirmación describe correctamente qué se puede deshacer.
- Los archivos no válidos se mueven sin errores de permisos en FAT32, exFAT y unidades de red.
- Se conservan los nombres internos con caracteres nulos y se omiten ediciones que podrían perder datos.

## Historial anterior (como Font Rename Neo)

Versiones 0.2.9 a 0.4.0: ver el [registro en inglés](CHANGELOG.md#prior-history-as-font-rename-neo).
