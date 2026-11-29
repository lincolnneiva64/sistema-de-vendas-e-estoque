/* Customer text only. Never writes customer records or normalizes during typing. */
(() => {
  'use strict';
  const configNode = document.getElementById('padronizacao-clientes-config');
  const form = document.getElementById('formCliente');
  if (!form || !configNode) return;
  const config = JSON.parse(configNode.textContent);
  if (!config) return;
  const catalogo = config.localidades;
  const particulas = new Set(config.particulas);
  const siglas = new Set(config.siglas);
  const chave = value => value.trim().replace(/\s+/gu, ' ').normalize('NFD')
    .replace(/\p{M}/gu, '').toLowerCase().replace(/ß/gu, 'ss');
  const capitalizar = value => {
    let primeira = true;
    return value.trim().replace(/\s+/gu, ' ').normalize('NFC').replace(/\p{L}+(?:['’]\p{L}+)*/gu, token => {
      const inicio = primeira;
      primeira = false;
      if (!inicio && particulas.has(token.toLowerCase())) return token.toLowerCase();
      if (siglas.has(token.toUpperCase()) || (token === token.toUpperCase() && /^(?=.)M{0,3}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$/u.test(token))) return token.toUpperCase();
      const titulo = part => part.slice(0, 1).toUpperCase() + part.slice(1).toLowerCase();
      if (/['’]/u.test(token)) return token.split(/(['’])/u).map((p, i) => i % 2 ? p
        : i === 0 && p.toLowerCase() === 'd' && !inicio ? 'd' : titulo(p)).join('');
      if (token !== token.toUpperCase() && token !== token.toLowerCase()) return token;
      return titulo(token);
    });
  };
  const localidadeValida = value => /^[\p{L}\p{M}\p{N} \-–‑'’.,()/ºª&]*$/u.test(value);
  const acentos = value => (value.normalize('NFD').match(/\p{M}/gu) || []).length;
  const campos = [...form.querySelectorAll('[data-padronizar-cliente]')];
  const iniciais = new Map(campos.map(e => [e, e.value]));
  function atualizarBairros() {
    const cidade = document.getElementById('id_cidade').value;
    const conhecidos = catalogo.bairros_por_cidade[chave(cidade)] || {};
    const lista = document.getElementById('localidades-bairros');
    lista.replaceChildren(...Object.values(conhecidos).sort((a, b) => a.localeCompare(b, 'pt-BR'))
      .map(nome => Object.assign(document.createElement('option'), {value: nome})));
  }
  function preparar(campo) {
    const nome = campo.dataset.padronizarCliente;
    if (nome === 'cidade' || nome === 'bairro') {
      const erro = document.getElementById(`${nome}-localidade-erro`);
      const valido = localidadeValida(campo.value);
      erro.classList.toggle('clientes-error', !valido);
      erro.textContent = valido ? '' : `${nome === 'cidade' ? 'Cidade' : 'Bairro'} contém um caractere não permitido. Remova barras verticais (|), símbolos de marcação ou caracteres invisíveis.`;
      campo.setCustomValidity(erro.textContent);
      if (!valido) { campo.setAttribute('aria-invalid', 'true'); return false; }
      campo.removeAttribute('aria-invalid');
    }
    // An unchanged existing spelling stays untouched until the operator edits it.
    if (campo.value !== iniciais.get(campo)) {
      const nomes = catalogo[nome];
      const candidato = capitalizar(campo.value);
      const conhecido = nomes?.[chave(campo.value)];
      const fixa = (config.canonicas?.[nome] || []).some(v => chave(v) === chave(campo.value));
      campo.value = conhecido && (fixa || acentos(conhecido) >= acentos(candidato)) ? conhecido : candidato;
    }
    if (nome === 'cidade') atualizarBairros();
    return true;
  }
  document.getElementById('localidades-cidades').replaceChildren(
    ...Object.values(catalogo.cidade).sort((a, b) => a.localeCompare(b, 'pt-BR'))
      .map(nome => Object.assign(document.createElement('option'), {value: nome})));
  atualizarBairros();
  for (const campo of campos) {
    campo.addEventListener('blur', () => preparar(campo));
    campo.addEventListener('input', () => {
      if (campo.matches('[aria-invalid=true]') && localidadeValida(campo.value)) {
        campo.removeAttribute('aria-invalid');
        campo.setCustomValidity('');
        document.getElementById(`${campo.dataset.padronizarCliente}-localidade-erro`).textContent = '';
        document.getElementById(`${campo.dataset.padronizarCliente}-localidade-erro`).classList.remove('clientes-error');
      }
    });
  }
  form.addEventListener('submit', event => {
    let primeiroErro;
    for (const campo of campos) if (!preparar(campo) && !primeiroErro) primeiroErro = campo;
    if (primeiroErro) {
      event.preventDefault();
      event.stopImmediatePropagation();
      primeiroErro.focus();
    }
  }, true);
})();
