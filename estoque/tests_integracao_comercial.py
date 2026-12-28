"""Efeito da redução de uma nota na sugestão. Só executado no banco de teste."""
from django.test import TransactionTestCase
from django.urls import reverse
from .tests_exportacao_compras import abrir
from .tests_saldos_pedido import Cenario, D, sp
from .services.exportacao_compras import pendencias
from .services.reposicao_fornecedor import quantidade_reposicao, classificar_reposicao, atividades_comerciais
from .models import ItemVenda


class SaldoReaberto(Cenario, TransactionTestCase):
    def test_reposicao_apos_edicao(self):
        item=self.item('Reposicao apos edicao',10,10)
        produto=item.produto
        produto.estoque_minimo=0
        produto.save(update_fields=['estoque_minimo'])
        venda=self.vender((item,10))
        def conferir(esperado):
            produto.refresh_from_db()
            self.p.refresh_from_db()
            referencia={produto.pk:produto}
            saldo=pendencias(referencia)[0].get(produto.pk,D(0))
            vendido=ItemVenda.objects.get(venda=venda,produto=produto).quantidade
            estoque=produto.quantidade
            faixa=classificar_reposicao(produto,atividades_comerciais(referencia)[produto.pk],saldo)['faixa_reposicao']
            self.assertEqual(faixa,'automatica')
            q=quantidade_reposicao(estoque,produto.estoque_minimo,vendido,saldo)[1]
            sem=quantidade_reposicao(estoque,produto.estoque_minimo,vendido,D(0))[1]
            resposta=self.client.get(reverse('estoque:exportar_compras'),{'escopo':'todos'})
            self.assertEqual(resposta.status_code,200)
            aba=abrir(resposta.content)['Produtos']
            linha=next(row for row in aba.iter_rows(min_row=2,values_only=True) if str(row[0])==str(produto.pk))
            print('XLSX9',linha[13],linha[15],linha[16],linha[28])
            self.assertEqual((D(str(linha[15])),D(str(linha[28]))),(saldo,q))
            print('REPOSICAO9',self.p.status,estoque,vendido,saldo,q,sem)
            self.assertEqual((estoque,vendido,saldo,q,sem),tuple(map(D,esperado)))
        conferir(('0','10','0','12','12'))
        self.vender((item,8),venda=venda)
        conferir(('2','8','2','9.6','7.6'))
