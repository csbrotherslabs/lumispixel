"""Ordinary settings only. UAT and test profiles keep their own controls."""

from django.core.exceptions import ImproperlyConfigured

# Raising the production ceiling requires a separate reviewed release.
PRODUCTION_CEILING = "off"
_STAGES = ("off", "ownership", "requests", "review")


def local_blockers(*, env, debug, database, environment, storage, uploads):
    """Report failed criteria only, never connection strings, paths or secrets."""
    checks = {
        "settings_module_not_config_settings": env.get("DJANGO_SETTINGS_MODULE") == "config.settings",
        "debug_off": debug is True,
        "storage_environment_not_dev": environment == "dev",
        "gallery_storage_not_local": storage == "local",
        "upload_storage_not_local": uploads == "local",
        "database_not_postgresql": database.get("ENGINE") == "django.db.backends.postgresql",
        "database_host_not_loopback": database.get("HOST") in ("localhost", "127.0.0.1", "::1"),
        "database_name_not_lumispixel_local": database.get("NAME") == "lumispixel_local",
        "unexpected_database_options": not set(database.get("OPTIONS", {})) - {"application_name", "sslmode"},
        "postgres_routing_override": not any(env.get(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE")),
    }
    return tuple(reason for reason, passed in checks.items() if not passed)


def gallery_flags(*, env, debug, database, environment, storage, uploads):
    stage = "off"
    execution = False
    if env.get("DJANGO_SETTINGS_MODULE") == "config.settings":
        local = not local_blockers(env=env, debug=debug, database=database,
                                   environment=environment, storage=storage, uploads=uploads)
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
