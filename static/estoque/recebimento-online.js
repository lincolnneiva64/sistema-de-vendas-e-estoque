// Uma intenção já confirmada pelo operador, isolada por ambiente, usuário e cliente.
window.protegerRecebimentoOnline = function (form, confirmar, sinal, calcularPrevia) {
  const escopo = form.elements.escopo_online?.value;
  if (!escopo || window.ModoRua?.ativo) return null;
  const chave = "receber-v1:" + escopo;
  const painel = form.querySelector("#estadoRecebimentoOnline");
  const verificar = painel.querySelector("button");
  const texto = painel.querySelector("span");
  const original = confirmar.textContent;
  const intervalos = [1500, 3500, 8000, 16000, 30000, 60000];
  const origem = new URL(form.action).pathname;
  let registro, ocupado = false, timer, tentativa = 0, ausencias = 0;
  let podeRetomar = false;
  const controles = new Set();
  const ativo = () => !sinal.aborted && form.isConnected && !window.ModoRua?.ativo;

  function mostrar(mensagem, manual = false) {
    painel.hidden = false;
    texto.textContent = mensagem;
    verificar.hidden = !manual;
    verificar.textContent = podeRetomar ? "Retomar este recebimento" : "Verificar recebimento";
    verificar.disabled = ocupado;
    confirmar.setAttribute("aria-busy", String(ocupado));
  }
  function bloquear() {
    form.dataset.recebimentoPendente = "1";
    for (const campo of form.elements) {
      if (!campo.disabled && campo !== verificar && campo.type !== "hidden") {
        controles.add(campo);
        campo.disabled = true;
      }
    }
    confirmar.textContent = "Verificando recebimento...";
  }
  function liberar(aviso) {
    delete form.dataset.recebimentoPendente;
    for (const campo of controles) campo.disabled = false;
    controles.clear();
    confirmar.textContent = original;
    registro = null;
    tentativa = ausencias = 0;
    calcularPrevia();
    mostrar(aviso);
  }
  function aguardar() {
    if (tentativa >= intervalos.length) {
      podeRetomar = ausencias >= 2;
      confirmar.textContent = "Recebimento pendente";
      mostrar(podeRetomar ? "Ainda não localizado. Retome o mesmo recebimento."
        : "Recebimento pendente. Verifique o resultado antes de repetir.", true);
      return;
    }
    mostrar("Conexão interrompida. Aguardando para verificar o recebimento.");
    timer = setTimeout(() => executar("consultar"), intervalos[tentativa++]);
  }
  async function resumo(corpo) {
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(corpo));
    return Array.from(new Uint8Array(bytes), n => n.toString(16).padStart(2, "0")).join("");
  }
  function ler() {
    const salvo = localStorage.getItem(chave);
    if (salvo === null) return null;
    const dado = JSON.parse(salvo);
    if (!dado?.id || !dado.corpo || !dado.hash) throw Error();
    return dado;
  }
  function restaurar() {
    const dados = new URLSearchParams(registro.corpo);
    for (const campo of form.elements) {
      if (!["data_recebimento","valor","forma_pagamento","confirmar_credito",
            "destino_diferenca","dividas"].includes(campo.name)) continue;
      if (["radio","checkbox"].includes(campo.type)) {
        campo.checked = dados.getAll(campo.name).includes(campo.value);
      } else if (dados.has(campo.name)) campo.value = dados.get(campo.name);
    }
    calcularPrevia();
  }
  async function executar(acao) {
    if (!ativo() || ocupado || !registro) return;
    clearTimeout(timer);
    podeRetomar = false;
    ocupado = true;
    mostrar(acao === "gravar" ? "Registrando recebimento..." : "Verificando se o recebimento foi registrado...");
    const abortar = new AbortController();
    const limite = setTimeout(() => abortar.abort(), acao === "gravar" ? 20000 : 10000);
    try {
      const dados = new URLSearchParams(registro.corpo);
      const destino = new URL(registro.url, location.origin);
      if (dados.get("operacao_online") !== registro.id || dados.get("escopo_online") !== escopo
          || await resumo(registro.corpo) !== registro.hash
          || destino.origin !== location.origin || destino.pathname !== origem || !ativo()) {
        mostrar("Confira a identificação do recebimento. Nenhum novo envio foi feito.", true);
        return;
      }
      if (ler()?.id !== registro.id) {
        location.reload();
        return;
      }
      // A consulta usa o mesmo endpoint autenticado, mas nunca executa a baixa.
      const resposta = await fetch(registro.url, {
        method:"POST", credentials:"same-origin", mode:"same-origin", cache:"no-store", redirect:"error",
        headers:{"X-Recebimento":acao, "X-CSRFToken":form.elements.csrfmiddlewaretoken.value,
                 "Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"},
        body:registro.corpo, signal:abortar.signal
      });
      if (!ativo()) return;
      if ([401,403,409].includes(resposta.status)) {
        ausencias = 0;
        confirmar.textContent = "Recebimento pendente";
        mostrar(resposta.status === 409 ? "Dados divergentes. Confira o recebimento antes de continuar."
          : "Confira seu acesso e reabra a tela. Recebimento preservado.", true);
        return;
      }
      const resultado = await resposta.json();
      if (!ativo()) return;
      if (!resposta.ok || resultado.operacao !== registro.id || resultado.escopo !== escopo) throw Error();
      if (resultado.estado === "confirmada" && Number.isSafeInteger(resultado.recibo) && resultado.recibo > 0
          && resultado.url === origem.replace(/receber\/$/, "operacao/" + resultado.recibo + "/recebimento-confirmado/")) {
        mostrar("Recebimento confirmado com sucesso.", true);
        confirmar.textContent = "Recebimento confirmado";
        sessionStorage.setItem("receberClienteAcoesRecibo", JSON.stringify({
          origem, criadoEm:Date.now(), chave, operacao:registro.id, recibo:resultado.recibo,
          topo:confirmar.getBoundingClientRect().top, acao:"Enviar recibo pelo WhatsApp"
        }));
        location.assign(resultado.url);
        return;
      }
      if (resultado.estado === "recusada" && resultado.aviso) {
        if (ler()?.id === registro.id) localStorage.removeItem(chave);
        liberar(resultado.aviso);
        return;
      }
      if (acao !== "consultar" || resultado.estado !== "ausente") throw Error();
      // Nem mesmo duas ausências provam que a primeira transação falhou.
      // Só repetir uma vez, com a reserva UNIQUE e o corpo imutável original.
      if (++ausencias >= 2 && !registro.repetido && Date.now() - registro.inicio < 120000) {
        registro.repetido = true;
        localStorage.setItem(chave, JSON.stringify(registro));
        timer = setTimeout(() => executar("gravar"), 0);
      } else aguardar();
    } catch (_) {
      ausencias = 0;
      if (ativo()) aguardar();
    } finally {
      clearTimeout(limite);
      ocupado = false;
      verificar.disabled = false;
      confirmar.setAttribute("aria-busy", "false");
    }
  }
  function recuperar() {
    if (!ativo() || ocupado) return;
    try {
      registro = ler();
      if (!registro) return;
      bloquear();
      restaurar();
      void executar("consultar");
    } catch (_) {
      bloquear();
      mostrar("Não foi possível ler o recebimento. Verifique o armazenamento e reabra a tela.");
    }
  }
  verificar.addEventListener("click", () => {
    if (ocupado || !ativo()) return;
    if (podeRetomar) {
      ausencias = 0;
      tentativa = 0;
      void executar("gravar");
    } else void executar("consultar");
  }, {signal:sinal});
  sinal.addEventListener("abort", () => clearTimeout(timer), {once:true});
  window.addEventListener("pageshow", e => {
    if (e.persisted && ativo()) location.reload();
  }, {signal:sinal});
  recuperar();
  return {
    get pendente() { return ocupado || !!registro || controles.size > 0; },
    async enviar() {
      if (this.pendente || !ativo()) return;
      ocupado = true;
      const campos = new URLSearchParams(new FormData(form));
      campos.delete("csrfmiddlewaretoken");
      bloquear();
      mostrar("Registrando recebimento...");
      let nova = false;
      try {
        const id = form.elements.operacao_online.value;
        form.elements.operacao_online.value = crypto.randomUUID();
        campos.set("operacao_online", id);
        const corpo = campos.toString();
        const hash = await resumo(corpo);
        function reservar() {
          registro = ler();
          if (registro || !ativo()) return;
          registro = {id, corpo, hash, url:form.action, inicio:Date.now()};
          localStorage.setItem(chave, JSON.stringify(registro));
          nova = true;
        }
        if (navigator.locks) await navigator.locks.request(chave, reservar);
        else reservar();
      } catch (_) {
        mostrar("Não foi possível proteger o recebimento. Confira o armazenamento e reabra a tela.");
        return;
      } finally {
        ocupado = false;
        confirmar.setAttribute("aria-busy", "false");
      }
      await executar(nova ? "gravar" : "consultar");
    }
  };
};
