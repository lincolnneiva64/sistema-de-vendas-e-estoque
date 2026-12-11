(function () {
  'use strict';
  function campos(form) {
    const acao = form.querySelector('[name="acao_gestao"]:checked')?.value;
    form.querySelectorAll('[data-gestao-campos]').forEach(area => {
      area.hidden = area.dataset.gestaoCampos !== acao;
      area.querySelectorAll('input,select').forEach(input => {
        input.disabled = area.hidden;
        input.required = !area.hidden;
      });
    });
    form.elements.observacao.required = false;
    const data = acao === 'reprogramar' && form.elements.modalidade.value === 'data';
    form.querySelector('[data-data-programacao]').hidden = !data;
    form.elements.nova_data.disabled = !data;
    form.elements.nova_data.required = data;
    form.querySelector('[data-gestao-salvar]').disabled = !acao;
  }
  function feedback(area, texto, erro) {
    area.textContent = texto && erro ? '⚠ ' + texto : texto; area.classList.toggle('erro', !!erro);
  }
  document.addEventListener('change', event => {
    const form = event.target.closest('[data-gestao-pendencia]');
    if (form && !form.dataset.enviando) campos(form);
  });
  function atualizarCard(section, data) {
    const article = section.closest('.rota-card');
    const a = data.andamento;
    if(data.planejamento_bloqueado) {
      article.querySelector('[data-gestao-editar]')?.remove();
      article.querySelector('[data-gestao-excluir]')?.remove();
    }
    const status = article.querySelector('[data-rota-andamento]');
    status.textContent = a.texto; status.classList.remove('aguardando','parcial','concluida'); status.classList.add(a.codigo);
    const area = article.querySelector('[data-rota-progresso]');
    area.querySelector('[data-progresso-contador]').textContent = a.concluidas + ' de ' + a.total + ' entregas concluídas';
    const bar = area.querySelector('progress'); bar.value = a.concluidas; bar.max = a.total || 1; bar.className = a.codigo;
    const wrapper = document.createElement('div'); wrapper.innerHTML = data.html;
    const novo = wrapper.firstElementChild;
    section.replaceWith(novo);
    const total = document.querySelector('[data-total-pendencias]');
    if (total) {
      total.textContent = data.total_pendencias + ' pendencia(s)';
      total.closest('.entregas-pendencias-card').hidden = data.total_pendencias === 0;
    }
    feedback(novo.querySelector('[data-gestao-feedback]'), data.mensagem, false);
  }
  document.addEventListener('submit', async event => {
    const form = event.target.closest('[data-gestao-pendencia]');
    if (!form) return;
    event.preventDefault();
    if (form.dataset.enviando) return;
    const button = form.querySelector('[data-gestao-salvar]');
    const erro = form.querySelector('[data-gestao-erro]');
    const body = new FormData(form);
    const controles = Array.from(form.elements).map(input => [input,input.disabled]);
    controles.forEach(([input]) => {input.disabled=true;});
    form.dataset.enviando = 'true'; button.disabled = true;
    button.textContent = 'Salvando decisão...';
    const spinner = document.createElement('span'); spinner.className='planejamento-processando'; spinner.setAttribute('aria-hidden','true'); button.append(spinner);
    feedback(erro, '', false);
    try {
      const response = await fetch(form.action, {method:'POST',body,credentials:'same-origin',headers:{'X-Requested-With':'XMLHttpRequest'}});
      const data = await response.json();
      if (!response.ok || !data.realizada) {
        feedback(erro, data.erro || 'A decisão não foi gravada. Revise os dados e tente novamente.', true);
        form.querySelector('[data-gestao-atualizar]').hidden = false;
        return;
      }
      atualizarCard(form.closest('[data-gestao-rota]'), data);
    } catch (error) {
      feedback(erro, 'Não foi possível confirmar a resposta do servidor. Os dados foram preservados. Tente novamente; o mesmo envio não será duplicado.', true);
    } finally {
      delete form.dataset.enviando;
      controles.forEach(([input,disabled]) => {input.disabled=disabled;});
      button.disabled = false; button.textContent = 'Salvar decisão';
    }
  });
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-gestao-atualizar]');
    if (!button) return;
    const section = button.closest('[data-gestao-rota]');
    button.disabled = true;
    try {
      const response = await fetch(location.href, {credentials:'same-origin'});
      if (!response.ok) throw new Error();
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      const novo = doc.querySelector('[data-gestao-rota="'+section.dataset.gestaoRota+'"]');
      if (!novo) throw new Error();
      section.replaceWith(novo);
    } catch (error) {
      feedback(section.querySelector('[data-gestao-feedback]'), 'Não foi possível atualizar a pendência. Os dados foram preservados.', true);
    } finally { button.disabled=false; }
  });
})();
