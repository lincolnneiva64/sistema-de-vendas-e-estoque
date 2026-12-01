"""A single-date confirmation page, separate from the broad financial editors."""
from django import forms
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import ValidationError
from django.http import HttpResponseForbidden, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, render, redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import ContaReceber
from .services import vencimento_conta


class VencimentoContaForm(forms.Form):
    data_vencimento = forms.DateField(label='Novo vencimento', input_formats=['%Y-%m-%d', '%d/%m/%Y'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'autofocus': True}))
    confirmacao = forms.CharField(widget=forms.HiddenInput)


@never_cache
@require_http_methods(['GET', 'HEAD', 'POST'])
def corrigir(request, conta_id):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('sistema_login'))
    if not vencimento_conta.autorizado(request.user):
        return HttpResponseForbidden('Área restrita aos administradores autorizados.')
    try:
        cliente_id = forms.IntegerField(min_value=1, max_value=2**63-1).clean(request.GET.get('cliente_id'))
    except forms.ValidationError:
        return HttpResponseBadRequest('Selecione o cliente da conta.')
    conta = get_object_or_404(ContaReceber.objects.select_related('cliente', 'venda'), pk=conta_id, cliente_id=cliente_id)
    from .views import _url_retorno_segura
    retorno = _url_retorno_segura(request) or reverse('estoque:relatorios_vendas') + '#desempenho-localidades'
    try:
        confirmacao = vencimento_conta.preparar(conta, request.user) if request.method != 'POST' else None
    except ValidationError as erro:
        return HttpResponseBadRequest(' '.join(erro.messages))
    data_compra, sugerida, explicacao = vencimento_conta.sugestao(conta)
    form = VencimentoContaForm(request.POST if request.method == 'POST' else None,
                              initial={'data_vencimento': sugerida, 'confirmacao': confirmacao})
    status = 200
    if request.method == 'POST' and form.is_valid():
        try:
            _, alterada = vencimento_conta.corrigir(conta_id=conta.pk, cliente_id=cliente_id,
                usuario=request.user, confirmacao=form.cleaned_data['confirmacao'],
                novo_vencimento=form.cleaned_data['data_vencimento'])
        except ContaReceber.DoesNotExist:
            form.add_error(None, 'A conta não está mais disponível para este cliente. Volte ao relatório.')
            status = 409
        except ValidationError as erro:
            form.add_error(None, erro)
            status = 409
        else:
            if request.headers.get('Accept') == 'application/json':
                return JsonResponse({'ok': True, 'alterada': alterada})
            messages.success(request, 'Vencimento da conta atualizado.' if alterada else 'O vencimento informado já está registrado.')
            return redirect(retorno)
    return render(request, 'estoque/relatorios/vencimento_conta.html',
                  {'conta': conta, 'form': form, 'retorno_url': retorno,
                   'data_compra': data_compra, 'explicacao_sugestao': explicacao}, status=status)
