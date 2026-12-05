from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import BaseCommand, CommandError
from estoque.services.carga_associacoes_comerciais import preparar, aplicar


class Command(BaseCommand):
    help='Mostra a carga inicial sem gravar. Aplicação exige autorização, operador e hash da prévia.'

    def add_arguments(self,parser):
        parser.add_argument('--aplicar',action='store_true')
        parser.add_argument('--operador',type=int)
        parser.add_argument('--confirmar-hash')

    def handle(self,*args,**options):
        try:
            if options['aplicar']:
                if not options['operador'] or not options['confirmar_hash']:
                    raise CommandError('Informe --operador e --confirmar-hash; nada foi aplicado.')
                usuario=get_user_model().objects.get(pk=options['operador'])
                plano,digest=aplicar(usuario=usuario,hash_confirmado=options['confirmar_hash'])
            else:
                plano,digest=preparar()
            for p in plano:
                self.stdout.write('%s: %s categorias configuradas; %s exceções propostas.'%(p['nome'],sum(a!='sem' for a in p['afinidades'].values()),len(p['excecoes'])))
            self.stdout.write('Hash da prévia: '+digest)
            self.stdout.write('Carga aplicada e auditada.' if options['aplicar'] else 'SOMENTE PRÉVIA. Nenhuma alteração gravada.')
        except (ValidationError,PermissionDenied,get_user_model().DoesNotExist) as exc:
            raise CommandError(str(exc)) from exc
