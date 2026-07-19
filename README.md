# downloader/

Pasta com **um módulo por fonte de vídeo**. Cada módulo só sabe fazer uma
coisa: baixar o vídeo **cru** de um link daquela plataforma e salvar como
`original.mp4` na pasta que o pipeline principal (`kwai_pipeline.py`) já
preparou pra ele. O resto do pipeline (áudio, legenda, moldura, vídeo
final) é o mesmo pra qualquer fonte — não muda nada ali quando você
adiciona uma fonte nova aqui.

```
downloader/
├── __init__.py       # dispatch: escolhe o módulo certo pelo domínio do link
├── _utils.py          # HEADERS padrão + checagem de áudio (ffprobe), compartilhado
├── _ytdlp_base.py      # engine compartilhada de download via yt-dlp
├── kwai.py            # Kwai (requests + BeautifulSoup, sem yt-dlp)
├── instagram.py        # Instagram Reels/posts (yt-dlp)
├── twitter.py          # Twitter / X (yt-dlp)
└── tiktok.py           # TikTok (yt-dlp)
```

Arquivos com `_` na frente (`_utils.py`, `_ytdlp_base.py`) não são fontes —
são só código compartilhado usado pelos módulos de verdade.

---

## Contrato comum

Toda função de download segue a mesma assinatura:

```python
baixar_video_<fonte>(url: str, pasta_destino: Path, ...) -> str
```

- Recebe a `url` do vídeo e uma `pasta_destino` **que já existe** (o
  pipeline principal cria essa pasta antes de chamar o downloader, veja
  "Estrutura de pastas" abaixo).
- Salva o vídeo baixado como `original.mp4` dentro dela.
- Devolve o caminho (string) desse arquivo.
- Levanta `RuntimeError` com uma mensagem explicativa se algo der errado
  (link inválido, biblioteca faltando, conteúdo privado, etc.) — nunca
  retorna `None` silenciosamente.

Isso é o que permite o `downloader/__init__.py` escolher qualquer uma
delas dinamicamente, só olhando o domínio do link.

---

## Estrutura de pastas usada

Quem cria a pasta é o **pipeline principal**, não o downloader. A
estrutura é:

```
downloads/<data-de-hoje>/<dominio>/<id-do-video>/
    original.mp4    <- é isso que cada módulo desta pasta gera
```

Exemplo: um link do TikTok baixado hoje vira
`downloads/2026-07-19/tiktok.com/7351234567890123456/original.mp4`.

---

## Como o dispatch funciona (`__init__.py`)

```python
from downloader import baixar_video, FONTES_SUPORTADAS

caminho = baixar_video(url, pasta_destino)
```

`baixar_video()` pega o domínio da URL (ex: `tiktok.com`, `x.com`) e
procura em `FONTES_SUPORTADAS`, um dicionário `dominio -> função`:

```python
FONTES_SUPORTADAS = {
    "kwai.com": baixar_video_kwai,
    "instagram.com": baixar_video_instagram,
    "twitter.com": baixar_video_twitter,
    "x.com": baixar_video_twitter,
    "tiktok.com": baixar_video_tiktok,
}
```

Se o domínio não estiver na lista, levanta `RuntimeError` avisando quais
fontes estão disponíveis.

### Adicionando uma fonte nova no futuro

1. Crie `downloader/<fonte>.py` com uma função `baixar_video_<fonte>(url,
   pasta_destino) -> str` seguindo o contrato acima (se a fonte também
   for suportada pelo yt-dlp, é só reaproveitar `_ytdlp_base.baixar_com_ytdlp`,
   como `instagram.py`/`twitter.py`/`tiktok.py` fazem).
2. Importe a função em `__init__.py` e registre o(s) domínio(s) dela em
   `FONTES_SUPORTADAS`.

Nada mais precisa mudar — nem no `__init__.py` do dispatch, nem no
pipeline principal.

---

## Cada fonte, em detalhe

### `kwai.py` — Kwai

Não usa yt-dlp. Acessa a página do vídeo diretamente, lê o JSON embutido
na tag `<script id="VideoObject">` (que o próprio Kwai expõe) e baixa o
`contentUrl` de lá.

- **Bibliotecas:** `requests`, `beautifulsoup4`
- **Instalação:** `pip install requests beautifulsoup4`
- **Requisitos externos:** `ffprobe` (parte do ffmpeg) — só usado pra
  conferir se o vídeo baixado tem áudio.
- **Assinatura:**
  ```python
  baixar_video_kwai(url: str, pasta_destino: Path) -> str
  ```
- **Argumentos:**
  | Nome | Obrigatório | Descrição |
  |---|---|---|
  | `url` | sim | Link do vídeo no Kwai, ex: `https://www.kwai.com/@user/video/xxxx` |
  | `pasta_destino` | sim | Pasta onde salvar `original.mp4` (já deve existir) |

### `instagram.py` — Instagram (Reels e posts com vídeo)

Usa yt-dlp, que resolve os links do Instagram sozinho (não precisamos
fazer scraping manual).

- **Bibliotecas:** `yt-dlp`
- **Instalação:** `pip install yt-dlp`
- **Requisitos externos:** `ffmpeg` no PATH (yt-dlp usa pra juntar vídeo +
  áudio quando vêm em streams separados)
- **Assinatura:**
  ```python
  baixar_video_instagram(url: str, pasta_destino: Path, cookies_path: str | None = None) -> str
  ```
- **Argumentos:**
  | Nome | Obrigatório | Descrição |
  |---|---|---|
  | `url` | sim | Link do Reel/post, ex: `https://www.instagram.com/reel/xxxx/` |
  | `pasta_destino` | sim | Pasta onde salvar `original.mp4` |
  | `cookies_path` | não | Caminho de um arquivo de cookies exportado do navegador — só necessário para conteúdo privado/restrito |

### `twitter.py` — Twitter / X

Também via yt-dlp. Funciona tanto com links `twitter.com` quanto `x.com`
(ambos os domínios estão registrados em `FONTES_SUPORTADAS` apontando pra
essa mesma função).

- **Bibliotecas:** `yt-dlp`
- **Instalação:** `pip install yt-dlp`
- **Requisitos externos:** `ffmpeg` no PATH
- **Assinatura:**
  ```python
  baixar_video_twitter(url: str, pasta_destino: Path, cookies_path: str | None = None) -> str
  ```
- **Argumentos:** mesmos de `instagram.py` (`url`, `pasta_destino`, `cookies_path` opcional). Ex. de `url`: `https://x.com/usuario/status/1234567890`

### `tiktok.py` — TikTok

Também via yt-dlp (normalmente já baixa sem a marca d'água do TikTok).

- **Bibliotecas:** `yt-dlp`
- **Instalação:** `pip install yt-dlp`
- **Requisitos externos:** `ffmpeg` no PATH
- **Assinatura:**
  ```python
  baixar_video_tiktok(url: str, pasta_destino: Path, cookies_path: str | None = None) -> str
  ```
- **Argumentos:** mesmos de `instagram.py`. Ex. de `url`: `https://www.tiktok.com/@user/video/xxxx`

---

## Instalação rápida (tudo de uma vez)

```bash
pip install requests beautifulsoup4 yt-dlp
```

(`ffmpeg`/`ffprobe` precisam estar instalados no sistema e no PATH — não
são pacotes Python, então não entram no `pip install`.)

---

## Sobre `_ytdlp_base.py`

Não é uma fonte, é a "engine" compartilhada entre `instagram.py`,
`twitter.py` e `tiktok.py` — evita repetir a mesma configuração do
yt-dlp três vezes. Ela expõe:

- `verificar_ytdlp() -> bool`: confere se o pacote `yt-dlp` está instalado.
- `baixar_com_ytdlp(url, pasta_destino, cookies_path=None, headers=None) -> str`:
  faz o download de verdade, sempre salvando como `original.mp4`
  (`merge_output_format="mp4"` garante isso mesmo quando vídeo e áudio
  vêm em streams separados).

## Sobre `_utils.py`

Também não é uma fonte — reúne coisas usadas por mais de um módulo:

- `HEADERS_PADRAO`: um User-Agent "de navegador normal", usado nas
  requisições diretas do Kwai e como cabeçalho extra passado pro yt-dlp
  (vários sites bloqueiam requisições sem isso).
- `tem_audio(video_path) -> bool`: confere via `ffprobe` se o vídeo
  baixado realmente tem faixa de áudio.
