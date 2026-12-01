# SIGET · Cambios P2 + P3 + pedidos adicionales

## Pedidos adicionales
1. **CRUD de espacios curriculares**: ahora se pueden **editar** (`/materias/<id>/editar/`) y dar de **baja** (POST, auditada). Botones en `materias_list`.
2. **Materia con múltiples carreras**: la carrera principal + `carreras_adicionales` se eligen con **tickboxes** (CheckboxSelectMultiple). La principal se deshabilita en la lista de adicionales.
3. **Licencias y suplentes**: al asignar suplente por licencia **ya no se crea una designación SUP**. En la designación del docente que tomó licencia (listado, detalle y ficha del agente) se muestra un aviso: *"Cubierto por X · quedan N días"*. Es un dato **derivado** de las novedades (LIC/LT/P con suplente), por lo que al terminar la licencia la designación **vuelve sola a la normalidad**. (`CoberturaLicenciaService`, `_cobertura_licencia.html`.)

## P2
| N° | Qué se hizo |
|----|-------------|
| 11 | `materia_edit_view` y `materia_baja_view`; nomenclador de licencias editable (alta/edición/baja) para roles de gestión. |
| 12 | `gestion/tests/` como paquete por módulo; nuevos `test_cobertura.py`, `test_materias.py`, `test_p2.py` (recorrido de URLs × roles × parámetros basura, sin 500). |
| 13 | `views/` en paquete por tema; `services/` un archivo por servicio; grilla diaria extraída a `GrillaAsistenciaService` con prefetch. |
| 14 | `admin.py` con todos los modelos (Auditoría solo lectura); `is_staff` solo para Administración. |
| 15 | `requirements.txt` reducido a lo que se usa. |

## P3
| N° | Qué se hizo |
|----|-------------|
| 16 | README actualizado (estructura, tests, entorno, roles, cobertura). |
| 17 | `unique_together` → `UniqueConstraint` (migración **0005**); estilos comunes en `static/css/siget.css`. |
| 18 | Páginas 403/404/500 ya existían en `templates/`. |

## Migraciones
- `0004_cargo_materia_carreras_adicionales` y `0005_unique_constraints` (escrita a mano).

## Qué verificar en tu máquina (importante)
No pude ejecutar Django aquí: solo hice `compileall`, pyright (0 errores) y revisión de plantillas. Corré:
```
py manage.py makemigrations --check --dry-run
py manage.py migrate
py manage.py test --parallel
py manage.py check
```
Y revisá a mano: editar una materia con tickboxes; designaciones (listado/detalle) y ficha del agente con un docente en licencia con suplente.

## Limitaciones
- `models.py` no se dividió en paquete (para no tocar migraciones).
- La vista de asistencia diaria quedó más corta pero no llega a 60 líneas.
- Suplencias/designaciones SUP creadas en pruebas anteriores pueden seguir en tu BD de desarrollo; podés darlas de baja. El flujo manual "Designar suplencia" sigue creando SUP a propósito.
- Los códigos de cargo 101–501 son de ejemplo: reemplazalos por los reales.
- Logos duplicados en `assets/` vs `static/img/`: no pude verificar los binarios; borrá uno de los dos juegos a mano.
