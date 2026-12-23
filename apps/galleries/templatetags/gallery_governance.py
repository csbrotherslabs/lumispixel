from django import template
from apps.galleries.ownership_flags import management_enabled

register = template.Library()
register.simple_tag(management_enabled)
