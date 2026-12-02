"""Copied into an exact Git export by the isolated compatibility test only."""


def main():
    import json
    import os
    from decimal import Decimal

    os.environ['SECRET_KEY']='compatibilidade-descartavel'
    os.environ['DATABASE_URL']='sqlite:///:memory:'
    os.environ['DJANGO_SETTINGS_MODULE']='inventario.test_settings'
    os.environ['ESTOQUE_FISICO_INDIVISIVEL_HABILITADO']='False'
    import psycopg2
    from psycopg2.extensions import parse_dsn
    expected=json.loads(os.environ['FISICO_COMPAT_DATABASE'])
    real_connect=psycopg2.connect


    def connect(dsn=None,*args,**kwargs):
        params=parse_dsn(dsn or '');params.update(kwargs)
        if (params.get('host')!='127.0.0.1' or str(params.get('port'))!=str(expected['PORT'])
            or params.get('dbname',params.get('database'))!=expected['NAME']
            or params.get('user')!='inventario_fixture' or params.get('service') or params.get('hostaddr')):
            raise RuntimeError('Conexao fora do cluster descartavel recusada.')
        c=real_connect(dsn,*args,**kwargs)
        with c.cursor() as cur:
            cur.execute("SELECT current_setting('data_directory')")
            actual=cur.fetchone()[0]
        c.rollback()
        if actual!=os.environ['FISICO_COMPAT_DIRECTORY']:
            c.close();raise RuntimeError('Identidade de cluster divergente.')
        return c


    psycopg2.connect=connect
    from django.conf import settings
    settings.DATABASES={'default':expected}
    import django
    django.setup()
    from django.db import transaction,DatabaseError
    from estoque.views import _baixar_estoque_produto,_devolver_estoque_produto,_finalizar_compra_com_financeiro

    if os.environ.get('FISICO_COMPAT_BLOCK_ID'):
        try:
            with transaction.atomic():
                _baixar_estoque_produto(int(os.environ['FISICO_COMPAT_BLOCK_ID']),Decimal(1),unidade='KG')
        except DatabaseError:
            print('RESULTADO_COMPAT='+json.dumps({'escritor_antigo':'recusado_pelo_banco'}))
        else:
            raise AssertionError('Escritor antigo alterou produto ativo!')
    else:
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from estoque.models import Produto,Compra,ItemCompra
        from estoque.services.vendas import criar_ou_atualizar_venda
        from io import StringIO
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from uuid import uuid4
        user=get_user_model().objects.create_superuser('compat-'+uuid4().hex,'','teste')
        p=Produto.objects.create(nome='Produto ficticio compatibilidade',unidade_compra='FD',
            quantidade=5,preco_compra=10,preco_vista=15,preco_prazo=16)
        with transaction.atomic():
            _baixar_estoque_produto(p.pk,Decimal(1),unidade='FD')
            _devolver_estoque_produto(p.pk,Decimal(1),unidade='FD')
        compra=Compra.objects.create(data_compra=timezone.localdate(),data_vencimento=timezone.localdate(),
            tipo_pagamento='aprazo',total=10)
        ItemCompra.objects.create(compra=compra,produto=p,quantidade=1,unidade='FD',preco_unitario=10,valor_total=10)
        _finalizar_compra_com_financeiro(compra)
        venda=criar_ou_atualizar_venda(usuario=user,dados=dict(data_venda=timezone.localdate().isoformat(),
            tipo_pagamento='avista',operador=user.get_username(),total='15',
            itens=[dict(produto_id=p.pk,produto_nome=p.nome,quantidade='1',unidade='FD',preco_unitario='15')])).venda
        p.refresh_from_db()
        try:
            call_command('publicar_cancelamento','--plan',stdout=StringIO())
            gate='aceita'
        except CommandError as e:
            gate=str(e)
        print('RESULTADO_COMPAT='+json.dumps(dict(saldo=str(p.quantidade),total_venda=str(venda.total),
            quantidade_venda=str(venda.itens.get().quantidade),conta_compra=str(compra.contas_pagar.get().valor_original),gate=gate)))


if __name__ == '__main__':
    main()
