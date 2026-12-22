"use strict";

const $ = (id) => document.getElementById(id);
let arquivos = [];
let trabalho = null;
let temporizador = null;

function mostrarErro(mensagem) {
  const alerta = $("alerta");
  alerta.textContent = mensagem || "";
  alerta.hidden = !mensagem;
  if (mensagem) alerta.scrollIntoView({ behavior: "smooth", block: "center" });
}

async function api(caminho, opcoes = {}) {
  const resposta = await fetch(caminho, opcoes);
  const dados = await resposta.json().catch(() => ({}));
  if (!resposta.ok) {
    throw new Error(dados.detail || `Erro ${resposta.status}. Tente de novo.`);
  }
  return dados;
}

function marcarPasso(numero) {
  document.querySelectorAll("#passos li").forEach((item) => {
    const passo = Number(item.dataset.passo);
    item.classList.toggle("ativo", passo === numero);
    item.classList.toggle("feito", passo < numero);
  });
}

function tamanhoLegivel(bytes) {
  if (bytes > 1024 * 1024) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function desenharArquivos() {
  const lista = $("lista-arquivos");
  lista.innerHTML = "";
  arquivos.forEach((arquivo, indice) => {
    const item = document.createElement("li");
    item.innerHTML = `<span class="nome"></span><span>${tamanhoLegivel(arquivo.size)}</span>`;
    item.querySelector(".nome").textContent = `${indice + 1}. ${arquivo.name}`;
    const subir = document.createElement("button");
    subir.textContent = "↑";
    subir.title = "Mover para cima (ordem das páginas)";
    subir.disabled = indice === 0;
    subir.onclick = () => {
      [arquivos[indice - 1], arquivos[indice]] = [arquivos[indice], arquivos[indice - 1]];
      desenharArquivos();
    };
    const remover = document.createElement("button");
    remover.textContent = "Remover";
    remover.onclick = () => {
      arquivos.splice(indice, 1);
      desenharArquivos();
    };
    item.append(subir, remover);
    lista.append(item);
  });
  $("enviar").disabled = arquivos.length === 0;
}

function adicionarArquivos(novos) {
  arquivos = arquivos.concat(Array.from(novos));
  desenharArquivos();
}

$("arquivos").addEventListener("change", (evento) => adicionarArquivos(evento.target.files));
const zona = $("zona");
["dragover", "dragenter"].forEach((nome) =>
  zona.addEventListener(nome, (evento) => {
    evento.preventDefault();
    zona.classList.add("arrastando");
  })
);
["dragleave", "drop"].forEach((nome) =>
  zona.addEventListener(nome, (evento) => {
    evento.preventDefault();
    zona.classList.remove("arrastando");
  })
);
zona.addEventListener("drop", (evento) => adicionarArquivos(evento.dataTransfer.files));

$("enviar").onclick = async () => {
  mostrarErro("");
  const botao = $("enviar");
  botao.disabled = true;
  botao.textContent = "Analisando as páginas…";
  try {
    const formulario = new FormData();
    arquivos.forEach((arquivo) => formulario.append("files", arquivo));
    formulario.append("title", $("titulo").value);
    formulario.append("author", $("autor").value);
    formulario.append("language", $("idioma").value);
    formulario.append("layout_mode", $("modo").value);
    formulario.append("use_first_page_as_cover", $("capa").checked);
    trabalho = await api("/api/jobs", { method: "POST", body: formulario });
    desenharPaginas();
    $("passo-conferir").hidden = false;
    marcarPasso(2);
    $("passo-conferir").scrollIntoView({ behavior: "smooth" });
  } catch (erro) {
    mostrarErro(erro.message);
  } finally {
    botao.disabled = arquivos.length === 0;
    botao.textContent = "Analisar páginas";
  }
};

function rotuloLayout(pagina) {
  return pagina.layout === "spread" ? "Duas páginas" : "Uma página";
}

function desenharPaginas() {
  const ativas = trabalho.source_pages.filter((p) => !p.discarded);
  const descartadas = trabalho.source_pages.length - ativas.length;
  const duplas = ativas.filter((p) => p.layout === "spread").length;
  const totalLivro = ativas.length + duplas;
  $("resumo-paginas").textContent =
    `${trabalho.source_pages.length} imagens/PDF → ${totalLivro} páginas de livro ` +
    `(${duplas} com duas páginas, ${ativas.length - duplas} com uma` +
    (descartadas ? `, ${descartadas} descartada(s) fora do livro` : "") + ").";
  $("processar").disabled = ativas.length === 0;
  $("processar").textContent =
    ativas.length === 0
      ? "Restaure uma página para ler o texto"
      : "Ler o texto (OCR)";
  const grade = $("paginas");
  grade.innerHTML = "";
  trabalho.source_pages.forEach((pagina) => {
    const cartao = document.createElement("div");
    cartao.className =
      "pagina" +
      (pagina.layout === "spread" ? " dupla" : "") +
      (pagina.discarded ? " descartada" : "");
    const confianca = Math.round(pagina.confidence * 100);
    cartao.innerHTML = `
      <div class="miniatura">
        <img alt="Miniatura de ${pagina.source_name}"
             src="/api/jobs/${trabalho.id}/pages/${pagina.id}/thumbnail">
        ${pagina.layout === "spread" ? '<span class="dobra"></span>' : ""}
      </div>
      <p class="rotulo">${pagina.index + 1}. ${rotuloLayout(pagina)}</p>
      <p class="motivo">Detectado: ${pagina.detected_layout === "spread" ? "duas" : "uma"}
        (${confianca}% de certeza)</p>
      ${pagina.discarded ? '<p class="selo-descartada">Descartada — fora do EPUB</p>' : ""}`;
    const alternar = document.createElement("button");
    alternar.className = "alternar";
    alternar.textContent =
      pagina.layout === "spread" ? "Corrigir: é uma página" : "Corrigir: são duas páginas";
    alternar.onclick = async () => {
      try {
        trabalho = await api(`/api/jobs/${trabalho.id}/pages/${pagina.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            layout: pagina.layout === "spread" ? "single" : "spread",
          }),
        });
        desenharPaginas();
      } catch (erro) {
        mostrarErro(erro.message);
      }
    };
    alternar.disabled = Boolean(pagina.discarded);
    const descartar = document.createElement("button");
    descartar.className = "descartar";
    descartar.textContent = pagina.discarded
      ? "Restaurar página"
      : "Descartar página";
    descartar.title = pagina.discarded
      ? "Voltar a incluir esta página no livro"
      : "Não ler nem incluir esta página (ex.: orelha do livro)";
    descartar.onclick = async () => {
      try {
        trabalho = await api(`/api/jobs/${trabalho.id}/pages/${pagina.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ discarded: !pagina.discarded }),
        });
        desenharPaginas();
      } catch (erro) {
        mostrarErro(erro.message);
      }
    };
    cartao.append(alternar, descartar);
    grade.append(cartao);
  });
}

async function aplicarLayoutGeral(layout) {
  try {
    trabalho = await api(`/api/jobs/${trabalho.id}/layout`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ layout }),
    });
    desenharPaginas();
  } catch (erro) {
    mostrarErro(erro.message);
  }
}
$("todas-auto").onclick = () => aplicarLayoutGeral("auto");
$("todas-duas").onclick = () => aplicarLayoutGeral("spread");
$("todas-uma").onclick = () => aplicarLayoutGeral("single");

$("processar").onclick = async () => {
  mostrarErro("");
  $("processar").disabled = true;
  $("progresso").hidden = false;
  try {
    trabalho = await api(`/api/jobs/${trabalho.id}/process`, { method: "POST" });
    acompanharProgresso();
  } catch (erro) {
    mostrarErro(erro.message);
    $("processar").disabled = false;
  }
};

function acompanharProgresso() {
  clearInterval(temporizador);
  temporizador = setInterval(async () => {
    try {
      trabalho = await api(`/api/jobs/${trabalho.id}`);
    } catch (erro) {
      clearInterval(temporizador);
      mostrarErro(erro.message);
      return;
    }
    $("barra-preenchida").style.width = `${trabalho.progress}%`;
    $("progresso-texto").textContent = trabalho.message;
    if (trabalho.status === "review" || trabalho.status === "exported") {
      clearInterval(temporizador);
      $("processar").disabled = false;
      desenharRevisao();
      $("passo-revisar").hidden = false;
      marcarPasso(3);
      $("passo-revisar").scrollIntoView({ behavior: "smooth" });
    } else if (trabalho.status === "error") {
      clearInterval(temporizador);
      $("processar").disabled = false;
      mostrarErro(trabalho.error || "O OCR falhou.");
    }
  }, 700);
}

function desenharRevisao() {
  const descartadas = trabalho.book_pages.filter((p) => p.discarded).length;
  $("resumo-revisao").textContent =
    trabalho.message +
    (descartadas
      ? ` ${descartadas} página(s) descartada(s) ficam fora do EPUB e do TXT.`
      : "");
  const area = $("revisao");
  area.innerHTML = "";
  trabalho.book_pages.forEach((pagina) => {
    const bloco = document.createElement("div");
    bloco.className = "revisao-pagina" + (pagina.discarded ? " descartada" : "");
    const confianca =
      pagina.confidence == null
        ? ""
        : `<span class="${pagina.confidence < 0.75 ? "confianca-baixa" : ""}">
             confiança do OCR: ${Math.round(pagina.confidence * 100)}%</span>`;
    bloco.innerHTML = `
      <div class="cabecalho">
        <strong>Página ${pagina.index + 1}</strong>
        <span>${pagina.source_name} · ${pagina.side}</span>
        ${confianca}
        ${pagina.discarded ? '<span class="selo-descartada">Descartada — fora do EPUB</span>' : ""}
      </div>
      <label>Capítulo que começa nesta página (opcional)
        <input type="text" class="capitulo" placeholder="Ex.: Capítulo 1">
      </label>
      <label>Texto
        <textarea></textarea>
      </label>`;
    const campoCapitulo = bloco.querySelector(".capitulo");
    const campoTexto = bloco.querySelector("textarea");
    campoCapitulo.value = pagina.chapter || "";
    campoTexto.value = pagina.text || "";
    const salvar = async () => {
      try {
        await api(`/api/jobs/${trabalho.id}/book-pages/${pagina.index}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text: campoTexto.value, chapter: campoCapitulo.value }),
        });
        pagina.text = campoTexto.value;
        pagina.chapter = campoCapitulo.value;
      } catch (erro) {
        mostrarErro(erro.message);
      }
    };
    campoTexto.addEventListener("blur", salvar);
    campoCapitulo.addEventListener("blur", salvar);
    campoTexto.disabled = Boolean(pagina.discarded);
    campoCapitulo.disabled = Boolean(pagina.discarded);
    const descartar = document.createElement("button");
    descartar.className = "descartar";
    descartar.textContent = pagina.discarded
      ? "Restaurar página"
      : "Descartar página";
    descartar.title = pagina.discarded
      ? "Voltar a incluir esta página no EPUB e no TXT"
      : "Tirar esta página do EPUB e do TXT (ex.: orelha do livro)";
    descartar.onclick = async () => {
      try {
        trabalho = await api(
          `/api/jobs/${trabalho.id}/book-pages/${pagina.index}`,
          {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: campoTexto.value,
              chapter: campoCapitulo.value,
              discarded: !pagina.discarded,
            }),
          }
        );
        desenharRevisao();
      } catch (erro) {
        mostrarErro(erro.message);
      }
    };
    bloco.append(descartar);
    area.append(bloco);
  });
}

$("exportar").onclick = async () => {
  mostrarErro("");
  const botao = $("exportar");
  botao.disabled = true;
  botao.textContent = "Gerando os arquivos…";
  try {
    // Garante que edições ainda com foco sejam salvas antes de gerar.
    document.activeElement?.blur();
    await new Promise((resolve) => setTimeout(resolve, 350));
    trabalho = await api(`/api/jobs/${trabalho.id}/export`, { method: "POST" });
    $("baixar-epub").href = `/api/jobs/${trabalho.id}/download/epub`;
    $("baixar-txt").href = `/api/jobs/${trabalho.id}/download/txt`;
    const capitulos = trabalho.exports.chapters || [];
    const mantidas =
      trabalho.exports.kept_pages ??
      trabalho.book_pages.filter((p) => !p.discarded).length;
    $("resumo-download").textContent =
      `“${trabalho.title}” com ${mantidas} páginas e ` +
      `${capitulos.length} capítulo(s) no sumário: ${capitulos.join(" · ")}.`;
    $("passo-baixar").hidden = false;
    marcarPasso(4);
    $("passo-baixar").scrollIntoView({ behavior: "smooth" });
  } catch (erro) {
    mostrarErro(erro.message);
  } finally {
    botao.disabled = false;
    botao.textContent = "Gerar EPUB e TXT";
  }
};

$("novo-livro").onclick = () => window.location.reload();

api("/api/health")
  .then((saude) => {
    $("saude").textContent = saude.ocr_available
      ? `Motor de OCR pronto (${saude.ocr_engine}; idiomas: ${saude.ocr_languages.join(", ")}).`
      : "Atenção: o Tesseract não foi encontrado neste ambiente. Rode com Docker Compose para ele vir pronto.";
  })
  .catch(() => {});
