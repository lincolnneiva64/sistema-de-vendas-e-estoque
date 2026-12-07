from django import template
from estoque.services.pagamento_pix import dados_pix,chave_pix_visual

register=template.Library()
register.simple_tag(dados_pix,name='configuracao_pix')
register.filter('chave_pix_visual',chave_pix_visual)
