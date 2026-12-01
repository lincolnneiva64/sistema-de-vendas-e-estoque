"""As duas famílias de caminhos preservam callbacks e nomes do estoque."""
from uuid import UUID

from django.core.checks import run_checks, Tags
from django.test import SimpleTestCase
from django.urls import resolve, reverse

from estoque.urls import urlpatterns


class EstoqueUrlsTests(SimpleTestCase):
    def test_namespace_unico_e_caminhos_canonicos_preservados(self):
        self.assertFalse([aviso for aviso in run_checks(tags=[Tags.urls])
                          if aviso.id == 'urls.W005'])
        self.assertEqual(reverse('estoque:home'), '/')
        self.assertEqual(reverse('estoque:relatorios_vendas'), '/relatorios/vendas/')
        self.assertEqual(reverse('estoque:relatorios_classes_produtos'), '/relatorios/classes-produtos/')

    def test_todas_as_rotas_nomeadas_mantem_os_dois_acessos(self):
        for pattern in urlpatterns:
            if not pattern.name:
                continue
            kwargs = {}
            for nome, converter in pattern.pattern.converters.items():
                classe = type(converter).__name__
                kwargs[nome] = (1 if classe == 'IntConverter' else
                    UUID('00000000-0000-0000-0000-000000000001') if classe == 'UUIDConverter'
                    else 'teste')
            with self.subTest(url=pattern.name):
                url = reverse('estoque:' + pattern.name, kwargs=kwargs)
                canonical = resolve(url)
                legacy = resolve('/estoque' + url)
                self.assertIs(canonical.func, legacy.func)
                self.assertEqual(canonical.url_name, legacy.url_name)
                self.assertEqual(canonical.kwargs, legacy.kwargs)
                self.assertEqual(canonical.namespace, 'estoque')
                self.assertEqual(legacy.namespace, 'estoque_legado')
