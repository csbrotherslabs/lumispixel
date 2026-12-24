"""Ordinary settings only. UAT and test profiles keep their own controls."""

from django.core.exceptions import ImproperlyConfigured

# Raising the production ceiling requires a separate reviewed release.
PRODUCTION_CEILING = "off"
_STAGES = ("off", "ownership", "requests", "review")


def gallery_flags(*, env, debug, database, environment, storage, uploads):
    stage = "off"
    execution = False
    if env.get("DJANGO_SETTINGS_MODULE") == "config.settings":
        local = (
            debug is True and environment == "dev" and storage == uploads == "local"
            and database.get("ENGINE") == "django.db.backends.postgresql"
            and database.get("HOST") in ("localhost", "127.0.0.1", "::1")
            and database.get("NAME") == "lumispixel_local"
            and not set(database.get("OPTIONS", {})) - {"application_name", "sslmode"}
            and not any(env.get(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"))
        )
        production = debug is False and environment == "prod" and storage == "b2"
        ceiling = "review" if local else PRODUCTION_CEILING if production else "off"
        # Explicit rollout stages never enable execution, even in development.
        execution = local and "LUMISPIXEL_GALLERY_STAGE" not in env
        requested = env.get("LUMISPIXEL_GALLERY_STAGE", "review" if local else "off")
        if requested not in _STAGES:
            raise ImproperlyConfigured("Invalid LUMISPIXEL_GALLERY_STAGE.")
        # Never silently substitute a lesser set of privileges for an invalid rollout.
        if _STAGES.index(requested) <= _STAGES.index(ceiling):
            stage = requested

    return {
        "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED": stage != "off",
        "GALLERY_DELETION_REQUESTS_ENABLED": stage in ("requests", "review"),
        "GALLERY_ASSET_REMOVAL_ENABLED": stage == "review",
        "GALLERY_DELETION_EXECUTION_ENABLED": execution and stage == "review",
    }
