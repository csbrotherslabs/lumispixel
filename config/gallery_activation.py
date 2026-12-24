"""Ordinary settings only. UAT and test profiles keep their own controls."""

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

# Raising the production ceiling requires a separate reviewed release.
PRODUCTION_CEILING = "off"
_STAGES = ("off", "ownership", "requests", "review")


def pin_path():
    return Path.home() / ".lumispixel" / "gallery-development.sha256"


def _database_identity(env, database):
    url = urlsplit(env.get("DATABASE_URL", ""))
    direct = [url.hostname, url.port or 5432, unquote(url.path.lstrip("/")), url.username]
    active = [database.get(key) for key in ("HOST", "PORT", "NAME", "USER")]
    return direct, active


def _development_ownership(env, debug, database, environment):
    """Database-only permission for the named development pool, never media mutations."""
    if (debug is not True or environment != "dev"
            or database.get("ENGINE") != "django.db.backends.postgresql"
            or database.get("NAME") != "lumispixel-dev-pool"
            or any(env.get(key) for key in ("PGHOSTADDR", "PGSERVICE", "PGSERVICEFILE"))):
        return False
    try:
        direct, active = _database_identity(env, database)
    except ValueError:
        return False
    return not _database_problems(env, database, direct, active)


def _database_problems(env, database, direct, active):
    problems = []
    if (not env.get("DATABASE_URL", "").lower().startswith(("postgres://", "postgresql://"))
            or not direct[0] or not direct[2] or not active[0] or not active[2]):
        problems.append("missing_database_identity")
    if any(re.search(r"(^|[._-])prod(uction)?($|[._-])", str(value), re.I)
           for value in (*direct, *active)):
        problems.append("production_target_label")
    options = database.get("OPTIONS", {})
    if (set(options) - {"application_name", "sslmode", "prepare_threshold"}
            or options.get("prepare_threshold") is not None):
        problems.append("unexpected_database_options")
    if options.get("sslmode") not in ("require", "verify-ca", "verify-full"):
        problems.append("database_tls_required")
    return problems


def development_identity(env, database):
    """Keep the existing fingerprint format and full deletion boundary."""
    direct, active = _database_identity(env, database)
    buckets = [env.get(key, "") for key in (
        "B2_BUCKET_NAME", "B2_SITE_BUCKET_NAME", "B2_PRIVATE_UPLOAD_BUCKET_NAME",
    )]
    endpoint = env.get("B2_ENDPOINT_URL", "").rstrip("/")
    problems = _database_problems(env, database, direct, active)
    if "production_target_label" not in problems and any(
            re.search(r"(^|[._-])prod(uction)?($|[._-])", name, re.I) for name in buckets):
        problems.append("production_target_label")
    if (len(set(buckets)) != 3 or not all(
            re.fullmatch(r"lumispixel-[a-z0-9-]+", name)
            and re.search(r"-dev(elopment)?(-|$)", name) for name in buckets)):
        problems.append("expected_three_distinct_development_buckets")
    if not endpoint.startswith("https://"):
        problems.append("expected_https_storage_endpoint")
    target = json.dumps([direct, active, buckets, endpoint, env.get("B2_REGION")])
    return hashlib.sha256(target.encode()).hexdigest(), problems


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
    if storage == uploads == "b2" and debug is True and environment == "dev":
        for key in ("gallery_storage_not_local", "upload_storage_not_local",
                    "database_host_not_loopback", "database_name_not_lumispixel_local",
                    "unexpected_database_options"):
            checks.pop(key)
        failures = [reason for reason, passed in checks.items() if not passed]
        if failures:
            return tuple(failures)
        try:
            identity, problems = development_identity(env, database)
        except ValueError:
            return ("invalid_database_identity",)
        if problems:
            return tuple(problems)
        try:
            current = pin_path().read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return ("development_pin_missing",)
        except (OSError, UnicodeError):
            return ("development_pin_unreadable",)
        return () if current == identity else ("development_target_changed",)
    return tuple(reason for reason, passed in checks.items() if not passed)


def gallery_flags(*, env, debug, database, environment, storage, uploads):
    stage = "off"
    execution = False
    ownership_only = False
    if env.get("DJANGO_SETTINGS_MODULE") == "config.settings":
        local = not local_blockers(env=env, debug=debug, database=database,
                                   environment=environment, storage=storage, uploads=uploads)
        # This additional path never changes the deletion ceiling, pin or execution flag.
        ownership_only = (not local and env.get("LUMISPIXEL_GALLERY_STAGE") != "off"
                          and _development_ownership(env, debug, database, environment))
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
        "GALLERY_OWNERSHIP_MANAGEMENT_ENABLED": stage != "off" or ownership_only,
        "GALLERY_DELETION_REQUESTS_ENABLED": stage in ("requests", "review"),
        "GALLERY_ASSET_REMOVAL_ENABLED": stage == "review",
        "GALLERY_DELETION_EXECUTION_ENABLED": execution and stage == "review",
    }
