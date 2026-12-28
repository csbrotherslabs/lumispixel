from django.apps import AppConfig


class SocialPreviewsConfig(AppConfig):
    name = "apps.social_previews"

    def ready(self):
        from importlib import import_module
        import_module(".signals", self.name)
