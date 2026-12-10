from django import template
from offline.origem_rua import identificar

register = template.Library()


@register.simple_tag(takes_context=True)
def origens_rua(context, objetos, tipo, campo=None):
    if context.get('rua_shell'):
        return ''
    if campo:
        objetos = [objeto[campo] for objeto in objetos]
    identificar(objetos, tipo)
    return ''
