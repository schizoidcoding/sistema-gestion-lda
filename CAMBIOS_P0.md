# Correcciones P0 (críticas) — SIGET

Verificado: `manage.py check` sin problemas · `makemigrations --check` sin cambios · **55 pruebas OK** (28 originales + 27 nuevas en `gestion/test_p0.py`).

| # | Problema | Qué se hizo | Archivos |
|---|----------|-------------|----------|
| 1 | Errores 500 con parámetros inválidos (`mes`, `anio`, ids, fechas, ids gigantes) | `gestion/utils.py`: `parse_int`, `parse_id`, `parse_fecha`, `parse_mes_anio`. Aplicadas en todas las vistas y en `SuplenciaForm`. Mes fuera de 1–12 ya no genera un Excel inválido | utils.py, views.py, forms.py |
| 2 | Grilla diaria caía con `dia_semana` vacío y solo veía un día por cátedra | Grilla y recepción usan las franjas `HorarioDesignacion` (`HorarioService.franjas_en_fecha_precargadas`, sin consultas por docente) | services/horarios.py, views.py |
| 3 | Sin control por rol | `gestion/permisos.py` (matriz única de roles) + `@rol_requerido` en las 27 vistas, 403 amigable, menú y dashboard ocultan lo no permitido; el POST del calendario exige Secretaría/Administración | permisos.py, context_processors.py, views.py, base.html, dashboard.html |
| 4 | Bajas por enlace GET | `@require_POST` en bajas de carrera y designación; 5 botones convertidos a `<form method="post">` con CSRF; se cerró una redirección abierta en `next` | views.py, 5 plantillas |
| 5 | Auditoría editable/borrable | `Auditoria` de solo-agregado (save/delete/update/delete masivo bloqueados). `get_client_ip` ya no confía en `X-Forwarded-For` salvo `TRUST_X_FORWARDED_FOR=True` | models.py, utils.py |

Además: páginas `403.html`, `404.html`, `500.html` (la 500 es autónoma porque Django la renderiza sin contexto).

## Matriz de roles
| Pantalla | Bedelía | Secretaría | Administración |
|---|:-:|:-:|:-:|
| Inicio, asistencia diaria, recepción de formularios, suplencias, consultas, alertas, calendario (ver), padrón y designaciones (ver) | ✔ | ✔ | ✔ |
| Altas/ediciones/bajas de docentes, cátedras, carreras, materias; licencias; importar CSV; procesamiento y Excel mensual; editar calendario | ✘ | ✔ | ✔ |
| Auditoría (consulta) | ✘ | ✔ | ✔ |
| Usuarios y permisos (`/admin/`) | ✘ | ✘ | ✔ (superusuario) |

Se cambia en un solo lugar: constantes `ROLES_*` de `gestion/permisos.py`.

## Cambios en pruebas existentes
- `setUp`: el usuario `testadmin` pertenece al grupo Administración.
- Las dos pruebas de baja ahora usan `POST` en lugar de `GET`.
