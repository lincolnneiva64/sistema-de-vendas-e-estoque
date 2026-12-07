"""Rodapé comum das imagens, sem modificar os pixels do documento original."""
from PIL import Image,ImageDraw
from .pagamento_pix import dados_pix,chave_pix_visual


def acrescentar_rodape_pix(imagem,fonte,quebrar_texto):
    dados=dados_pix();largura=imagem.width
    margem=30;esquerda=margem+24;direita=largura-margem-24
    titulo=fonte(38,True);texto=fonte(29);rotulo=fonte(27,True)
    chave=fonte(48,True);instrucao=fonte(25)
    medidor=ImageDraw.Draw(Image.new('RGB',(1,1)))
    linhas=quebrar_texto(medidor,'Copie a chave da mensagem abaixo e cole no aplicativo do seu banco.',instrucao,direita-esquerda)
    altura=274+len(linhas)*32
    resultado=Image.new('RGB',(largura,imagem.height+altura+24),'#f4f6f8')
    resultado.paste(imagem,(0,0))
    draw=ImageDraw.Draw(resultado);topo=imagem.height+8
    draw.rounded_rectangle((margem,topo,largura-margem,resultado.height-16),radius=22,fill='#dcfce7',outline='#22c55e',width=3)
    y=topo+18
    draw.text((esquerda,y),'Facilite seu pagamento via Pix!',font=titulo,fill='#14532d');y+=53
    draw.text((esquerda,y),'Favorecido: '+dados['titular'],font=texto,fill='#172b43');y+=36
    draw.text((esquerda,y),'Banco: '+dados['banco'],font=texto,fill='#172b43');y+=40
    draw.text((esquerda,y),'Chave Pix:',font=rotulo,fill='#172b43');y+=38
    box_largura=min(490,direita-esquerda);box_x=(largura-box_largura)//2
    draw.rounded_rectangle((box_x,y,box_x+box_largura,y+68),radius=12,fill='#ffffff',outline='#86efac',width=2)
    draw.text((largura/2,y+34),chave_pix_visual(dados['chave']),font=chave,fill='#14532d',anchor='mm');y+=81
    for linha in linhas:
        draw.text((esquerda,y),linha,font=instrucao,fill='#334155');y+=32
    return resultado
