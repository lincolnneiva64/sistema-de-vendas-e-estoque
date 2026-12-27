from django import forms
from django.db import DatabaseError
from django.http import FileResponse
from django.shortcuts import render

from .services.dot import MODULOS, gerar, limites
from .views_relatorios import somente_administrador
from .forms_relatorios import BELEM
from django.utils import timezone


class Filtro(forms.Form):
    modulo = forms.ChoiceField(label='Conteúdo',initial='todos',choices=[('todos','Pacote completo')]+[
        (k, rotulo) for k,(rotulo,_) in MODULOS.items()])
    periodo = forms.ChoiceField(label='Período',initial='completo',choices=[
        ('padrao','90 dias e resumos de 12 meses'),('escolhido','Escolher datas'),
        ('completo','Todo o histórico disponível')])
    inicio = forms.DateField(label='De',required=False,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))
    fim = forms.DateField(label='Até',required=False,widget=forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'}))

    def clean(self):
        dados = super().clean()
        if 'periodo' in dados:
            try:
                limites(timezone.localdate(timezone=BELEM),dados['periodo'],dados.get('inicio'),dados.get('fim'))
            except ValueError as erro:
                raise forms.ValidationError(str(erro)) from erro
        return dados


@somente_administrador
def exportar(request):
    form = Filtro(request.GET or None)
    status = 200
    if form.is_valid() and request.method == 'GET':
        try:
            arquivo, agora, tempos = gerar(**form.cleaned_data)
        except DatabaseError:
            form.add_error(None,'Não foi possível concluir a leitura. Tente um módulo ou intervalo menor. Nenhum pacote parcial foi enviado.')
            status = 503
        else:
            nome = f"Dot_{form.cleaned_data['modulo']}_{agora:%Y-%m-%d_%H-%M-%S}.zip"
            resposta = FileResponse(arquivo,as_attachment=True,filename=nome,content_type='application/zip')
            resposta['Server-Timing'] = ', '.join(f'dot-{k};dur={v}' for k,v in tempos.items())
            return resposta
    elif form.errors:
        status = 400
    return render(request,'estoque/relatorios/dot.html',{'form':form},status=status)

