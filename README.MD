# Folheia 📖

**Foto e PDF escaneado viram livro digital (EPUB).**

O Folheia recebe um PDF escaneado ou fotos das páginas de um livro, lê o texto
com OCR em português, limpa o resultado e monta um EPUB com sumário — tudo
rodando localmente, sem enviar arquivo nenhum para fora do seu computador.

Ele trata os dois casos reais de fotografia de livro:

- **Duas páginas por foto/PDF** (livro aberto): detecta a dobra, corta no meio
  e lê a página esquerda primeiro, depois a direita.
- **Uma página por foto/PDF**: lê a página inteira.

A detecção é automática, página a página, e você pode corrigir qualquer uma
na interface antes de rodar o OCR.

## Como rodar (um comando)

Com [Docker](https://docs.docker.com/get-docker/) instalado:

```bash
docker compose up --build
```

Depois abra <http://localhost:8000>.

O Docker já traz o motor de OCR (RapidOCR/PP-OCRv5 latino, modelos
pré-baixados na imagem) e o Tesseract de reserva — nada mais para
instalar. Os trabalhos ficam salvos na pasta `data/`. A imagem é maior
que a de um OCR simples (o motor moderno e suas bibliotecas somam
algumas centenas de MB); em troca, a leitura de scan envelhecido é bem
melhor.

### Sem Docker

Requer Python 3.11+. O motor principal (RapidOCR) instala pelo pip e
baixa os modelos (~12 MB) na primeira conversão; o Tesseract com
português no sistema é opcional, como reserva
(no Debian/Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-por`):

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```

## Como usar

1. **Enviar** — arraste o PDF ou as fotos (JPG, PNG, WEBP, TIFF). Se forem
   fotos, confira a ordem na lista; dá para reordenar. Informe título, autor,
   idioma e se as páginas vêm uma ou duas por foto (ou deixe detectar).
2. **Conferir páginas** — cada página aparece com miniatura e o que foi
   detectado. Corrija as que estiverem erradas com um clique; página dupla
   mostra a linha da dobra onde será cortada. Página que não entra no
   livro (orelha, contracapa) pode ser **descartada** aqui e nem passa
   pelo OCR — e restaurada se você mudar de ideia.
3. **Revisar texto** — o OCR roda com barra de progresso. Depois, cada página
   do livro aparece com o texto editável, a confiança do OCR e um campo para
   marcar onde cada capítulo começa (capítulos óbvios já vêm detectados).
   Aqui também dá para **descartar/restaurar** uma página: descartada sai
   do EPUB e do TXT.
4. **Baixar** — gere e baixe o **EPUB** (com capa e sumário clicável) e/ou o
   **TXT**.

A limpeza automática já remove número de página solto, cabeçalho/rodapé
repetido e junta palavras quebradas com hífen no fim da linha.

## Como funciona por dentro

| Parte | Tecnologia |
| --- | --- |
| Interface + API | FastAPI servindo HTML/CSS/JS (`static/`) |
| PDF → imagens | PyMuPDF, 250 dpi |
| Detecção 1 vs. 2 páginas | tinta por contraste local (funciona em papel envelhecido/amarelado) + faixa central sem texto (a dobra) + sombra da lombada + proporção |
| Corte do livro aberto | meio da faixa sem texto perto do centro |
| Pré-processamento | endireitar (deskew), branquear o papel dividindo pelo fundo local, ampliação, nitidez |
| OCR | RapidOCR (PP-OCRv5, modelo latino) em ONNX, com confiança por linha; Tesseract de reserva |
| EPUB | montado no padrão EPUB 3 (mimetype, OPF, navegação, capítulos) |

## Testes

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/ruff check app tests
node --check static/app.js
.venv/bin/pytest -q
```

Os testes cobrem a detecção de página simples/dupla (inclusive página larga
única e livro aberto em papel envelhecido com sombra da lombada), o corte na dobra com a ordem esquerda→direita, a limpeza do texto, a
estrutura válida do EPUB, o descarte/restauração de páginas antes do OCR
e na revisão, e o fluxo completo da API com OCR simulado — além de testes
de qualidade com OCR real (RapidOCR e Tesseract) numa página envelhecida
sintética com texto conhecido e piso de acurácia de palavras.
Nenhum material protegido é usado como fixture.

## Limites honestos

- A qualidade do EPUB depende da foto: página curvada, sombra ou desfoque
  geram erro de OCR. A tela de revisão existe para corrigir isso. Num scan
  envelhecido real de referência, ~92% das palavras saíram reais em
  português já na primeira leitura — o resto é revisão manual.
- O OCR é mais lento que o Tesseract puro (segundos por página em CPU
  comum); livro inteiro leva minutos, com barra de progresso.
- Tabelas, notas de rodapé e texto em duas colunas dentro da mesma página
  podem sair fora de ordem.
- Use para material seu, em domínio público ou com autorização de conversão.

## Design

A interface segue os princípios da skill `revenue-centric-design` (valor
antes de fricção, padrão inteligente com correção fácil, próximo passo sempre
claro), de Richard ([@richardrx](https://x.com/richardrx)). A cópia da parte
de texto da skill, com licença e atribuição, está em
[`skills/revenue-centric-design/`](skills/revenue-centric-design/) — veja
`ORIGEM.md` nela para a origem e o que ficou de fora.

## CI

O workflow de CI (lint, sintaxe do JS e testes com os dois motores de OCR)
está em [`ci/ci.yml`](ci/ci.yml). Para ativá-lo no GitHub, copie o arquivo
para `.github/workflows/ci.yml` — a integração usada para abrir a PR não tem
permissão de gravar workflows, por isso ele não foi enviado já no lugar.
