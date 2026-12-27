"""Always-on ORM hard-deletion safeguards; no deletion execution authority."""
from django.db.models.signals import pre_delete
from django.dispatch import receiver

from .models import User
from .erasure import guard_invited_account_delete


@receiver(pre_delete, sender=User, dispatch_uid="accounts.guard_invited_account_delete")
def protect_invited_account(sender, instance, using, **kwargs):
    current = sender.objects.using(using).select_for_update().filter(pk=instance.pk).first()
    if current is not None:
        guard_invited_account_delete(current, using=using)
