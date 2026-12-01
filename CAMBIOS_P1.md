# SIGET – Implementación de P1 y cambios solicitados

**No se pudo ejecutar Django en el entorno de trabajo: sólo se verificó la sintaxis (py_compile). Correr `python manage.py check`, `makemigrations --check` y `python manage.py test gestion.test_p1` antes de desplegar.**

## P1 del PDF
- **6 Certificados**: `gestion/validators.py::validar_certificado` (extensión, 5 MB, firma de bytes, nombre UUID); se aplica en el formulario y en `JustificacionService`. Descarga solo por `/media/<ruta>` (`views_sistema.media_protegida`, login + rol operativo). Ya no hay `static()` público.
- **7 DNI**: `^\d{7,8}$` conservando ceros; mismo validador en formulario y CSV; CUIL y teléfono validados.
- **8 Despliegue**: variables `DJANGO_*` (ver `.env.example`), `EMAIL_BACKEND`, credenciales demo solo con DEBUG, MySQL opcional (`DB_ENGINE=mysql`).
- **9 Usuarios**: `/usuarios/` (listar, crear, editar, baja lógica, cambio de clave), solo Administración, auditado; protege al último administrador.
- **10 Auditoría**: señales de login/logout/login fallido (`signals.py`), filtros por texto, usuario, acción y fechas.

## cambios_de_siget.txt
Hechos: 1 (tests divididos en `gestion/tests/`: base + 6 módulos temáticos + `test_p1.py`; para velocidad usar `manage.py test --parallel`), 2, 3, 4 (`utils.filtrar_sin_acentos`, en agentes, designaciones, usuarios y auditoría), 5 (formularios tocados), 6, 10, 11, 12, 14, 15, 16, 17, 18, 19 (servidor + interfaz), 20, 21.
7: `Materia.carrera` sigue siendo la carrera principal y se agregó `carreras_adicionales` (M2M); la materia aparece en todas.
8 y 9: modelo `Cargo` (código numérico, nombre, categoría: docente/bedel/secretaría/rector/conserje/otro), CRUD en el menú «Cargos» con baja lógica, y selector de cargo en la designación (el código se completa solo). Se siembran 5 cargos con códigos 101/201/301/401/501: **son placeholders, ajustalos a los códigos reales**.
Migración nueva: `0004_cargo_materia_carreras_adicionales.py`, escrita a mano: verificar con `makemigrations --check`.
13: ignorado a pedido.
Cambio de comportamiento a tener en cuenta: la grilla diaria solo lista docentes con cátedra ese día; con licencia presentada (formulario cargado) no se acepta "Presente".
Los tests viejos se adaptaron a esto; el original quedó fuera del repo. **Nada se ejecutó**: correr toda la suite.
