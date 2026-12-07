"""Texto informativo para WhatsApp; não gera cobrança nem movimentação financeira."""
import re
from django.conf import settings


def chave_pix_visual(chave):
    """Separação visual; nunca usar para clipboard ou link do WhatsApp."""
    chave=str(chave)
    return f'{chave[:3]} {chave[3:7]} {chave[7:]}' if len(chave)==11 else chave


def dados_pix():
    dados=settings.PAGAMENTO_PIX
    return {'chave':re.sub(r'[^0-9]','',str(dados['chave'])),
            'titular':str(dados['titular']).strip(),'banco':str(dados['banco']).strip()}
