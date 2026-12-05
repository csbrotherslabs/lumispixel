"""Request-local URL tag for existing workspace templates."""
from django import template
from django.template.defaulttags import URLNode, url as django_url
from django.utils.html import conditional_escape

from .workspace_links import scope_workspace_url

register = template.Library()


class WorkspaceURLNode(URLNode):
    def render(self, context):
        if self.asvar:
            rendered = super().render(context)
            context[self.asvar] = scope_workspace_url(context.get(self.asvar, ""))
            return rendered
        # Render once without HTML escaping, scope the URL, then escape it
        # using the same autoescape policy as Django's standard URL tag.
        with context.push():
            original = context.autoescape
            try:
                context.autoescape = False
                value = super().render(context)
            finally:
                context.autoescape = original
        value = scope_workspace_url(value)
        return conditional_escape(value) if original else value


@register.tag("url")
def workspace_url(parser, token):
    node = django_url(parser, token)
    return WorkspaceURLNode(node.view_name, node.args, node.kwargs, node.asvar)
