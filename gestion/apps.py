from django.apps import AppConfig


class GestionConfig(AppConfig):
    name = 'gestion'

    def ready(self):
        from . import signals  # noqa: F401  (auditoría de sesiones, RF-20)
