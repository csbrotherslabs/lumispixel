"""Local operator import. No API credentials, raw bills or payment operations."""
import json
from pathlib import Path
from uuid import UUID
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, IntegrityError
from apps.internal_ops.infrastructure_accounting import import_rate, import_cost, allocate_cost, require_operator

MAX_BYTES=8*1024*1024
MAX_RECORDS=500


def unique_object(pairs):
    obj={}
    for key,value in pairs:
        if key in obj:
            raise ValueError("Duplicate manifest field")
        obj[key]=value
    return obj


class Command(BaseCommand):
    help="Import reviewed monthly cost evidence, rates and allocations from a minimized JSON manifest."

    def add_arguments(self,parser):
        parser.add_argument("manifest")
        parser.add_argument("--actor-id",type=UUID,required=True,help="Active superuser account UUID.")
        parser.add_argument("--apply",action="store_true",help="Commit; default validates and rolls back.")

    def handle(self,*args,**options):
        try:
            with Path(options["manifest"]).open("rb") as stream:
                raw=stream.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:
                raise ValueError
            document=json.loads(raw,parse_float=str,object_pairs_hook=unique_object)
            if not isinstance(document,dict) or set(document)-{"rates","costs","allocations"}:
                raise ValueError
            groups=[document.get(k,[]) for k in ("rates","costs","allocations")]
            if any(not isinstance(rows,list) for rows in groups) or not 0<sum(map(len,groups))<=MAX_RECORDS:
                raise ValueError
            actor=get_user_model().objects.get(pk=UUID(str(options["actor_id"])))
            require_operator(actor)
            with transaction.atomic():
                for rows,fn in zip(groups,(import_rate,import_cost,allocate_cost)):
                    for row in rows:
                        if not isinstance(row,dict):
                            raise ValueError
                        fn(actor,row)
                if not options["apply"]:
                    transaction.set_rollback(True)
        except (OSError,ValueError,TypeError,KeyError,ValidationError,PermissionDenied,IntegrityError,get_user_model().DoesNotExist):
            raise CommandError("Manifest rejected; no evidence committed. Check scope, exact values, actor and conflicts.") from None
        self.stdout.write("Evidence import committed." if options["apply"] else "Evidence validated; dry run rolled back.")
