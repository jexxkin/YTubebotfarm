#!/usr/bin/env python3
"""
Pipeline de vídeo -> moldura arredondada + legenda queimada.

Suporta baixar de várias fontes (Kwai, Instagram, Twitter/X, TikTok — veja
a pasta downloader/), mas o resto do pipeline é o mesmo pra qualquer uma:

Etapas:
  1. Baixa o vídeo cru a partir do link (delegado pra downloader/, ver README lá).
  2. Extrai o áudio (ffmpeg).
  3. Transcreve o áudio com faster-whisper (gera .ass com legenda palavra-por-palavra).
  4. Gera o vídeo final: canvas 1080x1920 preto, vídeo original
     centralizado com cantos arredondados, e legenda queimada.

Requisitos (instale na sua máquina com GPU):
    pip install faster-whisper pillow pilmoji
    # + as libs de cada downloader (veja downloader/README.md)
    # ffmpeg precisa estar instalado e no PATH (com libass para legendas)
    # pilmoji é usado pra desenhar emoji COLORIDO de verdade na marca d'água/
    # título (precisa de internet: baixa a imagem do emoji na hora). Sem
    # internet ou sem a lib instalada, cai automaticamente pra texto sem emoji
    # colorido (só o texto normal, sem travar o script).

Uso:
    python kwai_pipeline.py "https://www.kwai.com/@user/video/xxxxx"
    python kwai_pipeline.py "https://www.tiktok.com/@user/video/xxxxx" --marca "@NavirClips" --titulo "O novinho da lancha kkkkkk"

Você pode rodar cada etapa isoladamente também (veja as funções abaixo).
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image, ImageDraw, ImageFont

from downloader import baixar_video, obter_dominio

try:
    from pilmoji import Pilmoji
    _TEM_PILMOJI = True
except ImportError:
    _TEM_PILMOJI = False

# ============================================================
# CONFIGURAÇÕES GERAIS (ajuste à vontade)
# ============================================================
CANVAS_W, CANVAS_H = 1080, 1920      # canvas final (formato Reels/Shorts)

# Moldura preta: 12px em todos os lados, EXCETO o topo, que agora é sempre
# maior (300px) — livre de conteúdo do vídeo, com espaço confortável pra
# logo + marca d'água + título.
MARGEM_ESQUERDA = 12
MARGEM_DIREITA = 12
MARGEM_BAIXO = 24    # um pouco maior que as laterais, como pedido
MARGEM_CIMA = 300

RAIO_BORDA = 60                      # raio dos cantos arredondados, em px
WHISPER_MODEL = "large-v3"           # troque para "medium"/"small" se não tiver GPU forte

# ---- Compressão do vídeo final ----
# CRF 18 é quase sem perdas (arquivo enorme, ~200 Mbps não é incomum).
# CRF ~23 é o "padrão" do x264, com ótima qualidade visual e um arquivo bem
# menor. Quanto MAIOR o CRF, menor o arquivo (e mais perda). "slow" comprime
# melhor que "medium" para o mesmo CRF (só demora mais pra codificar).
EXPORT_CRF = 23
EXPORT_PRESET = "slow"

# ---- Legenda palavra-por-palavra (arquivo .ass) ----
LEGENDA_COR = "#FFFFFF"       # cor da palavra em destaque (hex "#RRGGBB")
LEGENDA_ANIMACAO = True       # True = cada palavra dá um "pop" ao aparecer; False = estática
LEGENDA_FONTE = "Arial"
LEGENDA_TAMANHO = 78          # em px, já que o .ass usa a mesma resolução do canvas (1080x1920)
LEGENDA_PADDING_INFERIOR = 70 # distância da legenda até a borda INFERIOR do vídeo interno (não do canvas)
LEGENDA_PADDING_LATERAL = 40  # distância da legenda até as bordas laterais do vídeo interno

# ---- Marca d'água (topo) e título (logo abaixo dela, mesma faixa do topo) ----
# Ambos são opcionais e definidos na hora de rodar o script (linha de comando,
# veja main()) — não são fixos aqui no código. Renderizados como uma imagem
# PNG à parte (via Pillow/Pilmoji) e sobrepostos ao vídeo — não usam mais o
# .ass — porque assim o emoji sai colorido de verdade, sem depender do
# suporte a fontes coloridas do libass/ffmpeg (que nem sempre existe).
# Todos os tamanhos abaixo são os PADRÕES — dá pra aumentar ainda mais na
# hora de rodar o script, com --tamanho-marca / --tamanho-titulo / etc.
MARCA_DAGUA_FONTE_PADRAO = r"fonts\ABeeZee-Regular.otf"   # pode trocar com --fonte-marca
MARCA_DAGUA_TAMANHO = 60
MARCA_DAGUA_COR = "#FFFFFF"
MARCA_DAGUA_LOGO_PADRAO = r"logo\1.png"   # opcional: só usa se o arquivo existir
MARCA_DAGUA_LOGO_GAP = 14                 # espaço entre o logo e o texto da marca
LOGO_ESCALA = 1.3                         # logo fica um pouco maior que a altura do texto da marca

TITULO_FONTE_PADRAO = r"fonts\Compact-Regular.ttf"        # pode trocar com --fonte-titulo
TITULO_TAMANHO = 96
TITULO_COR = "#FFFFFF"
TITULO_GAP_ABAIXO_MARCA = 18   # espaço entre a marca d'água e o título, logo abaixo dela

# Emoji um pouco maior que o texto ao redor (fator de escala do Pilmoji)
EMOJI_ESCALA = 1.4

# ---- Fundo em vídeo (opcional) ----
# Se você passar --fundo, esse vídeo substitui o fundo preto: é ajustado pra
# cobrir o canvas inteiro SEM esticar (corta o excedente) e roda em loop
# infinito se for mais curto que o vídeo principal.
FUNDO_VIDEO_PADRAO = None   # ex: r"fundos\5.mp4"

# Alguns presets de cor prontos, caso queira só trocar o nome em vez de decorar hex:
CORES_LEGENDA = {
    "branco": "#FFFFFF",
    "amarelo": "#FFDD00",
    "verde": "#00FF88",
    "ciano": "#00E5FF",
    "vermelho": "#FF3B30",
    "rosa": "#FF2D95",
}


def _cor_hex_para_ass(hex_cor: str) -> str:
    """Converte '#RRGGBB' para o formato de cor do ASS: '&H00BBGGRR' (alpha,B,G,R)."""
    hex_cor = hex_cor.lstrip("#")
    r, g, b = hex_cor[0:2], hex_cor[2:4], hex_cor[4:6]
    return f"&H00{b}{g}{r}".upper()


# ============================================================
# ORGANIZAÇÃO DE PASTAS
# ------------------------------------------------------------
# Estrutura gerada para cada vídeo processado:
#
#   <pasta_base>/<data-de-hoje>/<dominio>/<id-do-video>/
#       original.mp4      <- vídeo baixado cru (sem edição nenhuma)
#       original.mp3      <- áudio extraído (etapa 2)
#       original.ass      <- legenda gerada (etapa 3)
#       original.txt      <- transcrição em texto (etapa 3)
#       final.mp4         <- vídeo final montado (etapa 4)
#       final_preview.png <- frame de conferência do vídeo final
#
# "data-de-hoje" é a data em que o script foi RODADO (não a data do vídeo).
# Isso deixa cada execução organizada por dia, depois por origem (domínio do
# link) e depois por vídeo (id extraído do link), sem misturar arquivos de
# vídeos diferentes na mesma pasta.
# ============================================================
PASTA_BASE = Path("downloads")  # pasta raiz onde tudo é criado; troque se quiser outro lugar


def obter_pasta_data(pasta_base: Path = PASTA_BASE) -> Path:
    """Pasta do dia em que o script está sendo rodado, ex: downloads/2026-07-19/."""
    return pasta_base / datetime.now().strftime("%Y-%m-%d")


def obter_id_do_link(url: str) -> str:
    """Extrai o ID do vídeo a partir do link (usa o último segmento não vazio do path).

    Ex: https://www.kwai.com/@user/video/123456789 -> "123456789"

    Se não conseguir achar nada útil no path, cai para um hash curto do link
    inteiro, só pra garantir que sempre teremos algum identificador estável.
    """
    segmentos = [s for s in urlparse(url).path.split("/") if s]
    if segmentos:
        return re.sub(r'[\\/*?:"<>|]', "", segmentos[-1])
    return hashlib.md5(url.encode("utf-8")).hexdigest()[:12]


def montar_pasta_do_video(url: str, pasta_base: Path = PASTA_BASE) -> Path:
    """Monta (e cria) a estrutura downloads/<data>/<dominio>/<id>/ para este link
    e devolve o Path já criado, pronto pra salvar os arquivos desse vídeo."""
    pasta = obter_pasta_data(pasta_base) / obter_dominio(url) / obter_id_do_link(url)
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _tem_audio(video_path: str) -> bool:
    """Verifica se o vídeo realmente tem faixa de áudio."""
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "a",
        "-show_entries", "stream=index", "-of", "csv=p=0",
        video_path,
    ]
    out = subprocess.run(cmd, capture_output=True, text=True).stdout.strip()
    return bool(out)


# ============================================================
# ETAPA 1 — Download do vídeo (Kwai, Instagram, Twitter/X, TikTok, ...)
# ------------------------------------------------------------
# A lógica de download de cada fonte agora mora na pasta downloader/, um
# módulo por rede social. baixar_video() escolhe o downloader certo com
# base no domínio do link — veja downloader/__init__.py e o README dessa
# pasta pra detalhes (bibliotecas, argumentos, contrato de cada função).
# ============================================================

# ============================================================
# ETAPA 2 — Extração de áudio (ffmpeg, mais leve que moviepy)
# ============================================================
def extrair_audio(video_path: str, audio_path: str | None = None) -> str:
    video_path = Path(video_path)
    audio_path = Path(audio_path) if audio_path else video_path.with_suffix(".mp3")

    print(f"[2/4] Extraindo áudio -> {audio_path.name}")
    cmd = [
        "ffmpeg", "-y", "-i", str(video_path),
        "-vn", "-acodec", "libmp3lame", "-b:a", "192k",
        str(audio_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    return str(audio_path)


# ============================================================
# ETAPA 3 — Transcrição com faster-whisper (gera .ass e .txt)
# ============================================================
def _ass_timestamp(segundos: float) -> str:
    h = int(segundos // 3600)
    m = int((segundos % 3600) // 60)
    s = int(segundos % 60)
    cs = int(round((segundos - int(segundos)) * 100))
    if cs == 100:  # arredondamento pode estourar pra 100 centésimos
        cs = 0
        s += 1
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _gerar_cabecalho_ass(cor_hex: str, margin_l: int = 40, margin_r: int = 40, margin_v: int = 140) -> str:
    cor_ass = _cor_hex_para_ass(cor_hex)
    return (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {CANVAS_W}\n"
        f"PlayResY: {CANVAS_H}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Palavra,{LEGENDA_FONTE},{LEGENDA_TAMANHO},{cor_ass},{cor_ass},&H00000000,"
        f"&H00000000,-1,0,0,0,100,100,0,0,1,4,0,2,{margin_l},{margin_r},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )


def transcrever_audio(audio_path: str, legenda_path: str | None = None,
                       modelo: str = WHISPER_MODEL,
                       cor: str = LEGENDA_COR, animacao: bool = LEGENDA_ANIMACAO) -> str:
    from faster_whisper import WhisperModel  # import tardio: só quem for transcrever precisa

    audio_path = Path(audio_path)
    legenda_path = Path(legenda_path) if legenda_path else audio_path.with_suffix(".ass")
    txt_path = audio_path.with_suffix(".txt")

    print(f"[3/4] Transcrevendo com faster-whisper ({modelo})...")
    try:
        model = WhisperModel(modelo, device="cuda", device_index=0, compute_type="float16")
    except Exception as e:
        print(f"      GPU indisponível ({e}), caindo para CPU (mais lento)...")
        model = WhisperModel(modelo, device="cpu", compute_type="int8")

    segments, info = model.transcribe(
        str(audio_path), beam_size=5, vad_filter=True, language="pt",
        word_timestamps=True,
    )
    print(
        f"      Duração detectada: {info.duration:.1f}s | "
        f"idioma: {info.language} (confiança {info.language_probability:.2f})"
    )

    total_palavras = 0
    with open(legenda_path, "w", encoding="utf-8") as f_ass, \
         open(txt_path, "w", encoding="utf-8") as f_txt:
        f_ass.write(_gerar_cabecalho_ass(cor))

        for seg in segments:
            texto_seg = seg.text.strip()
            h = int(seg.start // 3600)
            m = int((seg.start % 3600) // 60)
            s = int(seg.start % 60)
            f_txt.write(f"[{h:02d}:{m:02d}:{s:02d}] {texto_seg}\n")

            palavras = seg.words or []
            for idx, w in enumerate(palavras):
                total_palavras += 1
                inicio = w.start
                # A palavra some assim que termina de ser falada (sem esticar
                # até a próxima) — como pedido.
                fim = w.end

                palavra = w.word.strip().replace("{", "").replace("}", "")
                if animacao:
                    # Pop sutil: entra em 60% do tamanho, estoura pra 108% em
                    # 90ms e assenta em 100% aos 160ms.
                    tags = r"{\fscx60\fscy60\t(0,90,\fscx108\fscy108)\t(90,160,\fscx100\fscy100)}"
                else:
                    tags = ""

                f_ass.write(
                    f"Dialogue: 0,{_ass_timestamp(inicio)},{_ass_timestamp(fim)},"
                    f"Palavra,,0,0,0,,{tags}{palavra}\n"
                )

    if total_palavras == 0:
        print(
            "      ⚠️  Nenhuma fala foi detectada (0 palavras) — a legenda e o .txt "
            "ficaram vazios. Possíveis causas: o vídeo não tem fala (só música/efeitos), "
            "o VAD filtrou tudo, ou o áudio extraído está mudo/corrompido. "
            "Tente abrir o .mp3 gerado e ouvir se ele realmente tem som."
        )
    else:
        print(
            f"      Legenda gerada -> {legenda_path.name} ({total_palavras} palavra(s), "
            f"cor {cor}, animação {'ligada' if animacao else 'desligada'})"
        )
    return str(legenda_path)


# ============================================================
# ETAPA 4 — Composição: canvas preto + vídeo centralizado com
#            cantos arredondados + legenda queimada
# ============================================================
def _duracao_video(video_path: str) -> float:
    cmd = [

        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "csv=p=0", video_path,
    ]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()
    return float(out)


def _dimensoes_video(video_path: str) -> tuple[int, int]:
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,side_data_list",
        "-show_entries", "stream_tags=rotate",
        "-of", "json", video_path,
    ]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    data = json.loads(out)["streams"][0]
    w, h = data["width"], data["height"]

    # Muitos vídeos gravados em celular (e reempacotados por CDNs como o Kwai)
    # guardam o frame "deitado" internamente com uma flag de rotação de
    # 90°/270°. Sem considerar isso, calculamos a escala/máscara com base nas
    # dimensões erradas e o resultado final não bate com o vídeo exibido.
    rotacao = 0
    tags = data.get("tags", {})
    if "rotate" in tags:
        rotacao = int(tags["rotate"])
    for sd in data.get("side_data_list", []):
        if "rotation" in sd:
            rotacao = int(sd["rotation"])

    rotacao = rotacao % 360
    if rotacao in (90, 270, -90, -270):
        w, h = h, w
        print(f"      (rotação de {rotacao}° detectada no vídeo — dimensões ajustadas para {w}x{h})")

    return w, h


def _ajustar_margens_ass(conteudo_ass: str, margin_l: int, margin_r: int, margin_v: int) -> str:
    """Reescreve MarginL/MarginR/MarginV da linha 'Style: Palavra,...' do .ass.

    Isso é feito aqui (na montagem) e não na transcrição, porque só sabemos o
    tamanho/posição real do vídeo escalado depois de calcular a moldura — a
    legenda precisa ficar posicionada em cima do vídeo interno, não do canvas
    inteiro, senão pode acabar caindo na área da moldura preta.
    """
    padrao = re.compile(r"(Style: Palavra,[^\n]*?,2,)\d+,\d+,\d+,1")
    substituicao = rf"\g<1>{margin_l},{margin_r},{margin_v},1"
    novo_conteudo, n = padrao.subn(substituicao, conteudo_ass)
    if n == 0:
        print("      Aviso: não consegui ajustar as margens da legenda (padrão não encontrado); usando as originais.")
    return novo_conteudo


# Faixas Unicode que cobrem a grande maioria dos emojis usados no dia a dia.
_EMOJI_REGEX = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002B00-\U00002BFF"
    "\U0001F900-\U0001F9FF"
    "\u2000-\u206F\uFE0F"
    "]+"
)

# Fonte com glifos de emoji coloridos de verdade (COLR/bitmap), não só contorno.
# É a fonte padrão de emoji do Windows 10/11 — já vem instalada.
FONTE_EMOJI = "Segoe UI Emoji"


def _formatar_texto_com_emoji(texto: str, fonte_normal: str) -> str:
    """Envolve trechos de emoji com uma troca de fonte (\\fn) pra 'Segoe UI
    Emoji', que tem glifos coloridos de verdade — sem isso, o libass usa a
    fonte de texto normal (ex: Arial) como fallback, que só tem o emoji em
    contorno preto e branco, não colorido."""
    partes = []
    pos = 0
    for m in _EMOJI_REGEX.finditer(texto):
        if m.start() > pos:
            partes.append(texto[pos:m.start()])
        partes.append(f"{{\\fn{FONTE_EMOJI}}}{m.group()}{{\\fn{fonte_normal}}}")
        pos = m.end()
    partes.append(texto[pos:])
    return "".join(partes)


def _linha_texto_fixo(texto: str, x: int, y: int, tamanho: int, cor_hex: str,
                       duracao: float, ancora: int = 8, negrito: bool = True,
                       fonte: str = "Arial") -> str:
    """Monta uma linha 'Dialogue' do .ass com posição/estilo fixos via tags
    inline (\\pos, \\an, \\fs, \\c) — não depende de nenhum 'Style' definido no
    cabeçalho, então dá pra usar pra marca d'água/título junto com a legenda
    palavra-por-palavra sem conflito.
    ancora: código \\an do libass (8=topo-centro, 2=base-centro, 5=meio-centro).
    """
    texto = texto.replace("{", "").replace("}", "").replace("\n", " ")
    texto = _formatar_texto_com_emoji(texto, fonte)
    cor_ass = _cor_hex_para_ass(cor_hex)[4:]  # remove o prefixo de alpha "&H00", fica só BBGGRR
    b = 1 if negrito else 0
    tags = (
        f"{{\\an{ancora}\\pos({x},{y})\\fs{tamanho}\\b{b}\\fn{fonte}"
        f"\\c&H{cor_ass}&\\3c&H000000&\\bord3\\shad0}}"
    )
    return f"Dialogue: 1,0:00:00.00,{_ass_timestamp(duracao)},Palavra,,0,0,0,,{tags}{texto}\n"


def _localizar_fonte_sistema(negrito: bool = True) -> str:
    """Acha um arquivo .ttf/.otf do SISTEMA pro Pillow desenhar, usado como
    último recurso quando a fonte pedida pelo usuário não existe."""
    candidatos = [
        r"C:\Windows\Fonts\arialbd.ttf" if negrito else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\Arial Bold.ttf" if negrito else r"C:\Windows\Fonts\Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if negrito else
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if negrito else
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for c in candidatos:
        if os.path.exists(c):
            return c
    return "arial.ttf"  # último recurso: deixa o Pillow tentar resolver sozinho


def _resolver_fonte(caminho_preferido: str | None) -> str:
    """Usa o caminho de fonte pedido (ex: 'fonts\\ABeeZee-Regular.otf') se o
    arquivo existir; senão avisa e cai pra uma fonte padrão do sistema."""
    if caminho_preferido and os.path.exists(caminho_preferido):
        return caminho_preferido
    if caminho_preferido:
        print(f"      Aviso: fonte '{caminho_preferido}' não encontrada; usando fonte padrão do sistema.")
    return _localizar_fonte_sistema(negrito=True)


def _renderizar_faixa_topo(largura: int, altura: int, marca_dagua: str | None,
                            titulo: str | None, path: str,
                            fonte_marca_path: str | None = None,
                            fonte_titulo_path: str | None = None,
                            logo_path: str | None = None,
                            tamanho_marca: int | None = None,
                            tamanho_titulo: int | None = None,
                            escala_logo: float | None = None,
                            escala_emoji: float | None = None):
    """Desenha logo + marca d'água + título como uma imagem PNG transparente
    (largura x altura da faixa do topo) usando Pillow + Pilmoji, pra o emoji
    sair colorido de verdade — não depende do libass/ffmpeg terem suporte a
    fonte de emoji colorida, que nem sempre existe."""
    tamanho_marca = tamanho_marca or MARCA_DAGUA_TAMANHO
    tamanho_titulo = tamanho_titulo or TITULO_TAMANHO
    escala_logo = escala_logo or LOGO_ESCALA
    escala_emoji = escala_emoji or EMOJI_ESCALA

    img = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
    fonte_marca = _resolver_fonte(fonte_marca_path or MARCA_DAGUA_FONTE_PADRAO)
    fonte_titulo = _resolver_fonte(fonte_titulo_path or TITULO_FONTE_PADRAO)

    if not _TEM_PILMOJI:
        print(
            "      Aviso: biblioteca 'pilmoji' não instalada — marca d'água/título "
            "vão sair sem emoji colorido. Rode: pip install pilmoji"
        )

    # Logo opcional antes do nome da marca d'água (altura baseada no texto dela,
    # multiplicada por escala_logo pra poder ficar um pouco maior que o texto)
    logo_img = None
    logo_usado_path = logo_path or MARCA_DAGUA_LOGO_PADRAO
    if marca_dagua and logo_usado_path and os.path.exists(logo_usado_path):
        try:
            logo_original = Image.open(logo_usado_path).convert("RGBA")
            altura_logo = int(tamanho_marca * escala_logo)
            razao = altura_logo / logo_original.height
            logo_img = logo_original.resize(
                (max(1, int(logo_original.width * razao)), altura_logo)
            )
        except Exception as e:
            print(f"      Aviso: não consegui carregar o logo '{logo_usado_path}' ({e}); seguindo sem ele.")

    def _largura_texto(desenhador, texto, fonte):
        try:
            return desenhador.getsize(texto, font=fonte)[0]
        except AttributeError:
            return fonte.getlength(texto)

    def _kwargs_emoji(desenhador):
        if _TEM_PILMOJI and isinstance(desenhador, Pilmoji):
            return {"emoji_scale_factor": escala_emoji}
        return {}

    def _desenhar_linha_marca(desenhador, y):
        fonte = ImageFont.truetype(fonte_marca, tamanho_marca)
        cor_rgb = tuple(int(MARCA_DAGUA_COR.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        largura_texto = _largura_texto(desenhador, marca_dagua, fonte)
        largura_logo = (logo_img.width + MARCA_DAGUA_LOGO_GAP) if logo_img else 0
        largura_total = largura_logo + largura_texto
        x = (largura - largura_total) // 2
        if logo_img:
            img.paste(logo_img, (x, y), logo_img)
            x += logo_img.width + MARCA_DAGUA_LOGO_GAP
        desenhador.text((x, y), marca_dagua, cor_rgb, fonte, stroke_width=3, stroke_fill=(0, 0, 0),
                         **_kwargs_emoji(desenhador))

    def _desenhar_titulo(desenhador, y):
        fonte = ImageFont.truetype(fonte_titulo, tamanho_titulo)
        cor_rgb = tuple(int(TITULO_COR.lstrip("#")[i:i+2], 16) for i in (0, 2, 4))
        largura_texto = _largura_texto(desenhador, titulo, fonte)
        x = (largura - largura_texto) // 2
        desenhador.text((x, y), titulo, cor_rgb, fonte, stroke_width=3, stroke_fill=(0, 0, 0),
                         **_kwargs_emoji(desenhador))

    # Centraliza o bloco (marca + título) verticalmente dentro da faixa do topo
    altura_linha_marca = int(tamanho_marca * 1.3) if marca_dagua else 0
    altura_linha_titulo = int(tamanho_titulo * 1.3) if titulo else 0
    gap = TITULO_GAP_ABAIXO_MARCA if (marca_dagua and titulo) else 0
    altura_bloco = altura_linha_marca + gap + altura_linha_titulo
    y_inicial = max(0, (altura - altura_bloco) // 2)
    y_marca = y_inicial
    y_titulo = y_inicial + altura_linha_marca + gap

    def _desenhar_tudo(desenhador):
        if marca_dagua:
            _desenhar_linha_marca(desenhador, y_marca)
        if titulo:
            _desenhar_titulo(desenhador, y_titulo)

    try:
        if not _TEM_PILMOJI:
            raise RuntimeError("pilmoji indisponível")
        with Pilmoji(img) as desenhador:
            _desenhar_tudo(desenhador)
    except Exception as e:
        print(f"      Aviso: falha ao desenhar com pilmoji ({e}); usando texto simples sem emoji colorido.")
        img = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
        desenhador = ImageDraw.Draw(img)
        _desenhar_tudo(desenhador)

    img.save(path)


def _gerar_mascara_arredondada(w: int, h: int, raio: int, path: str):
    """Gera um PNG w x h em escala de cinza: PRETO fora / BRANCO dentro do
    retângulo arredondado. O filtro 'alphamerge' usa o BRILHO (luma) do
    segundo input como alfa — não o canal alfa dele — então a máscara
    precisa ser uma imagem sólida preto/branco, não uma transparência RGBA."""
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=raio, fill=255)
    mask.save(path)


def montar_video_final(video_path: str, legenda_path: str, output_path: str = "final.mp4",
                        titulo: str | None = None, marca_dagua: str | None = None,
                        fonte_marca: str | None = None, fonte_titulo: str | None = None,
                        logo: str | None = None, fundo_video: str | None = None,
                        tamanho_marca: int | None = None, tamanho_titulo: int | None = None,
                        escala_logo: float | None = None, escala_emoji: float | None = None):
    print("[4/4] Montando vídeo final (moldura + cantos arredondados + legenda)...")

    w_orig, h_orig = _dimensoes_video(video_path)

    # Área disponível dentro do canvas, respeitando a moldura
    max_w = CANVAS_W - MARGEM_ESQUERDA - MARGEM_DIREITA
    max_h = CANVAS_H - MARGEM_CIMA - MARGEM_BAIXO

    escala = min(max_w / w_orig, max_h / h_orig)
    novo_w = int(w_orig * escala) // 2 * 2   # arredonda pra par (exigência de codecs)
    novo_h = int(h_orig * escala) // 2 * 2

    # Centralizado horizontalmente; encostado logo abaixo da faixa reservada
    # no topo (120px). A "sobra" de espaço vertical fica toda embaixo, junto
    # com a margem inferior de 12px.
    pos_x = (CANVAS_W - novo_w) // 2
    pos_y = MARGEM_CIMA

    print(
        f"      Diagnóstico geometria: vídeo original {w_orig}x{h_orig} -> escalado "
        f"{novo_w}x{novo_h} | posição no canvas ({pos_x},{pos_y}) | canvas {CANVAS_W}x{CANVAS_H} | "
        f"raio da borda {RAIO_BORDA}px"
    )

    # Todos os arquivos temporários (máscara, faixa do topo, legenda ajustada)
    # ficam na mesma pasta do vídeo final, não no diretório atual — assim
    # não há risco de colisão entre execuções de vídeos diferentes rodando
    # ao mesmo tempo, e nada "vaza" pra fora da pasta organizada do vídeo.
    pasta_saida = Path(output_path).parent

    mask_path = str(pasta_saida / "mascara_temp.png")
    _gerar_mascara_arredondada(novo_w, novo_h, RAIO_BORDA, mask_path)

    duracao_video = _duracao_video(video_path)
    tem_palavras = os.path.exists(legenda_path) and os.path.getsize(legenda_path) > 0
    if not tem_palavras:
        print(
            "      Aviso: o arquivo de legenda está vazio (sem fala detectada). "
            "A marca d'água/título ainda serão adicionados, só não vai ter legenda de fala."
        )

    # A legenda de fala precisa ficar POR CIMA do vídeo interno (não na
    # moldura preta), então calculamos as margens com base no retângulo real
    # do vídeo escalado — não no canvas inteiro.
    margin_l = pos_x + LEGENDA_PADDING_LATERAL
    margin_r = (CANVAS_W - (pos_x + novo_w)) + LEGENDA_PADDING_LATERAL
    margin_v = (CANVAS_H - (pos_y + novo_h)) + LEGENDA_PADDING_INFERIOR

    if tem_palavras:
        with open(legenda_path, "r", encoding="utf-8") as f_orig:
            conteudo_ass = f_orig.read()
        conteudo_ass = _ajustar_margens_ass(conteudo_ass, margin_l, margin_r, margin_v)
        print(f"      Margens da legenda ajustadas: L={margin_l} R={margin_r} V={margin_v} (relativas ao vídeo interno)")

    tem_conteudo_legenda = tem_palavras

    # ---- Marca d'água + título: imagem PNG à parte (emoji colorido de verdade) ----
    faixa_topo_path = None
    if marca_dagua or titulo:
        faixa_topo_path = str(pasta_saida / "faixa_topo_temp.png")
        _renderizar_faixa_topo(
            CANVAS_W, MARGEM_CIMA, marca_dagua, titulo, faixa_topo_path,
            fonte_marca_path=fonte_marca, fonte_titulo_path=fonte_titulo, logo_path=logo,
            tamanho_marca=tamanho_marca, tamanho_titulo=tamanho_titulo,
            escala_logo=escala_logo, escala_emoji=escala_emoji,
        )
        if marca_dagua:
            print(f"      Marca d'água '{marca_dagua}' renderizada na faixa do topo")
        if titulo:
            print(f"      Título '{titulo}' renderizado na faixa do topo")

    # ---- Fundo em vídeo (opcional, substitui o preto) ----
    fundo_usado = fundo_video or FUNDO_VIDEO_PADRAO
    if fundo_usado and not os.path.exists(fundo_usado):
        print(f"      Aviso: fundo '{fundo_usado}' não encontrado; usando fundo preto padrão.")
        fundo_usado = None
    if fundo_usado:
        print(f"      Fundo em vídeo: {fundo_usado} (em loop, cobrindo o canvas sem esticar)")

    legenda_temp = None
    if tem_conteudo_legenda:
        # O filtro "subtitles" do ffmpeg é notoriamente instável no Windows com
        # caminhos que tenham subpastas, dois-pontos (letra de unidade) ou
        # caracteres especiais no meio — cada camada de parsing (ffmpeg,
        # libass) escapa esses caracteres de um jeito diferente, e é fácil
        # cair numa combinação que nenhuma delas entende (é exatamente esse
        # o motivo de tentarmos vários formatos abaixo). A forma mais robusta
        # de evitar o problema de vez é nem chegar perto dele: usamos um nome
        # de arquivo SIMPLES (sem espaço, sem parênteses, sem acento, e sem
        # nenhuma subpasta no meio do caminho) direto na pasta atual de
        # trabalho — só o vídeo/áudio/legenda "de verdade" ficam organizados
        # dentro de pasta_saida; este aqui é só um arquivo de passagem,
        # apagado assim que o vídeo termina de ser montado.
        sufixo_seguro = re.sub(r'[^A-Za-z0-9_-]', '_', pasta_saida.name) or "video"
        legenda_temp = f"legenda_temp_kwaipipeline_{sufixo_seguro}.ass"
        with open(legenda_temp, "w", encoding="utf-8") as f_temp:
            f_temp.write(conteudo_ass)

        # Em pastas sincronizadas com OneDrive (comum quando a "Área de Trabalho" é
        # redirecionada para a nuvem), um arquivo recém-criado pode ficar
        # momentaneamente bloqueado/indisponível para outros processos. Confirmamos
        # que dá pra abrir e ler o conteúdo antes de chamar o ffmpeg.
        for tentativa in range(15):
            try:
                with open(legenda_temp, "rb") as f:
                    conteudo = f.read()
                if conteudo:
                    break
            except OSError:
                pass
            time.sleep(0.3)
        else:
            raise RuntimeError(
                f"Não consegui confirmar que '{legenda_temp}' ficou pronto para leitura. "
                "Se sua pasta de trabalho estiver dentro do OneDrive, tente mover o "
                "projeto para uma pasta local comum (ex: C:\\kwai) e rodar de novo."
            )

        print(
            f"      Diagnóstico legenda: {os.path.abspath(legenda_temp)} | "
            f"existe={os.path.exists(legenda_temp)} | tamanho={os.path.getsize(legenda_temp)} bytes | "
            f"cwd={os.getcwd()}"
        )

    tem_audio = _tem_audio(video_path)
    if not tem_audio:
        print("      Aviso: não encontrei faixa de áudio no vídeo de origem!")

    # Índices dos inputs extras (além do vídeo=0 e máscara=1), atribuídos na
    # mesma ordem em que são adicionados ao comando ffmpeg mais abaixo.
    idx_seguinte = 2
    idx_fundo = None
    if fundo_usado:
        idx_fundo = idx_seguinte
        idx_seguinte += 1
    idx_topo = None
    if faixa_topo_path:
        idx_topo = idx_seguinte
        idx_seguinte += 1

    def _montar_filtro(legenda_expr: str | None) -> tuple[str, str]:
        partes = [
            # Formatos de pixel explícitos antes do alphamerge: sem isso, em
            # algumas versões/builds do ffmpeg o vídeo principal pode não ganhar
            # canal alfa de verdade (autonegociação de formato falha
            # silenciosamente) e o resultado sai sem arredondamento nenhum,
            # mesmo sem erro no comando.
            f"[0:v]scale={novo_w}:{novo_h},format=yuva420p[escalado]",
            f"[1:v]format=gray[mascara_luma]",
            f"[escalado][mascara_luma]alphamerge[arredondado]",
        ]
        if idx_fundo is not None:
            # Cobre o canvas inteiro SEM esticar: escala mantendo a proporção
            # até cobrir totalmente, depois corta o excedente (crop). O loop
            # em si já é feito na entrada do ffmpeg (-stream_loop -1).
            partes.append(
                f"[{idx_fundo}:v]scale={CANVAS_W}:{CANVAS_H}:force_original_aspect_ratio=increase,"
                f"crop={CANVAS_W}:{CANVAS_H},setsar=1[fundo]"
            )
        else:
            partes.append(f"color=c=black:s={CANVAS_W}x{CANVAS_H}[fundo]")
        partes.append(f"[fundo][arredondado]overlay={pos_x}:{pos_y}:shortest=1[comvideo]")
        label = "comvideo"
        if idx_topo is not None:
            # A faixa do topo (marca d'água + título), já renderizada como PNG
            # com emoji colorido de verdade (Pillow/Pilmoji).
            partes.append(f"[{label}][{idx_topo}:v]overlay=0:0[comtopo]")
            label = "comtopo"
        if legenda_expr is not None:
            partes.append(f"[{label}]subtitles={legenda_expr}[saida]")
            label = "saida"
        return ";".join(partes), label

    def _montar_cmd(filtro: str, label_final: str) -> list:
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-i", mask_path,
        ]
        if idx_fundo is not None:
            # -stream_loop -1 faz o ffmpeg repetir o vídeo de fundo indefinidamente
            # se ele for mais curto que o vídeo principal.
            cmd += ["-stream_loop", "-1", "-i", fundo_usado]
        if idx_topo is not None:
            cmd += ["-i", faixa_topo_path]
        cmd += [
            "-filter_complex", filtro,
            "-map", f"[{label_final}]",
        ]
        if tem_audio:
            cmd += ["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k", "-ar", "44100"]
        cmd += ["-c:v", "libx264", "-crf", str(EXPORT_CRF), "-preset", EXPORT_PRESET, output_path]
        return cmd

    ultimo_erro = None
    sucesso = False
    try:
        if not tem_conteudo_legenda:
            # Sem legenda: só uma tentativa, não há caminho de arquivo envolvido.
            cmd = _montar_cmd(*_montar_filtro(None))
            try:
                resultado = subprocess.run(cmd, cwd=os.getcwd(), capture_output=True, text=True, timeout=600)
            except subprocess.TimeoutExpired:
                raise RuntimeError("ffmpeg travou por mais de 10 minutos montando o vídeo. Verifique o vídeo de entrada.")
            sucesso = resultado.returncode == 0
            ultimo_erro = resultado.stderr
        else:
            # Tenta algumas variações de como referenciar o arquivo de legenda dentro
            # do filtro, já que esse é um ponto historicamente instável do ffmpeg no
            # Windows. Para no primeiro formato que funcionar.
            abs_escapado = os.path.abspath(legenda_temp).replace("\\", "/").replace(":", r"\:")
            candidatos = [
                legenda_temp,                 # nome relativo simples
                f"./{legenda_temp}",          # relativo explícito
                f"'{legenda_temp}'",          # relativo entre aspas simples
                abs_escapado,                 # absoluto com escape do ":"
            ]
            for i, candidato in enumerate(candidatos, start=1):
                cmd = _montar_cmd(*_montar_filtro(candidato))
                try:
                    resultado = subprocess.run(cmd, cwd=os.getcwd(), capture_output=True, text=True, timeout=600)
                except subprocess.TimeoutExpired:
                    print(f"      Tentativa {i} travou por mais de 10 minutos, tentando próximo formato...")
                    ultimo_erro = "timeout"
                    continue
                if resultado.returncode == 0:
                    sucesso = True
                    if i > 1:
                        print(f"      (formato de legenda #{i} funcionou: {candidato})")
                    break
                ultimo_erro = resultado.stderr
                print(f"      Tentativa {i} falhou ({candidato}), tentando próximo formato...")
    finally:
        if os.path.exists(mask_path):
            os.remove(mask_path)
        if faixa_topo_path and os.path.exists(faixa_topo_path):
            os.remove(faixa_topo_path)
        if legenda_temp and os.path.exists(legenda_temp):
            os.remove(legenda_temp)

    if not sucesso:
        print("\n===== ffmpeg stderr da última tentativa =====")
        print(ultimo_erro)
        print("=============================================\n")
        raise RuntimeError(
            "Nenhum formato de caminho de legenda funcionou. Copie o bloco de "
            "stderr acima e me envie para eu investigar mais a fundo."
        )


    # Confirma no final se o áudio realmente foi parar no arquivo de saída
    saida_tem_audio = _tem_audio(output_path)
    print(f"      Vídeo final salvo em: {output_path}")
    print(f"      Áudio no arquivo final: {'SIM' if saida_tem_audio else 'NÃO'}")
    if tem_audio and not saida_tem_audio:
        print("      ⚠️  O vídeo de origem tinha áudio, mas ele não foi para o arquivo final. Verifique o comando ffmpeg acima.")

    # Extrai automaticamente um frame do meio do vídeo pra conferência visual
    # rápida (cantos arredondados, moldura, legenda) sem precisar rodar ffmpeg
    # à parte. Abra esse PNG diretamente (fora do preview do VS Code).
    try:
        duracao_final = _duracao_video(output_path)
        preview_path = str(Path(output_path).with_name(Path(output_path).stem + "_preview.png"))
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{duracao_final / 2:.2f}", "-i", output_path,
             "-frames:v", "1", preview_path],
            cwd=os.getcwd(), capture_output=True, timeout=60,
        )
        if os.path.exists(preview_path):
            print(f"      Preview de um frame salvo em: {preview_path} (abra fora do VS Code pra conferir cantos/legenda)")
    except Exception as e:
        print(f"      (não consegui gerar o preview automático: {e})")

    return output_path


# ============================================================
# MAIN — roda o pipeline inteiro
# ============================================================
def main():
    import argparse

    parser = argparse.ArgumentParser(description="Baixa um vídeo do Kwai e monta com moldura, legenda, marca d'água e título.")
    parser.add_argument("url", help="Link do vídeo no Kwai")
    parser.add_argument("--titulo", default=None, help='Título grande na faixa do topo, ex: "O novinho da lancha kkkkkk"')
    parser.add_argument("--marca", default=None, help='Marca d\'água na faixa do topo, ex: "@NavirClips"')
    parser.add_argument("--fonte-marca", default=None, help=r'Fonte da marca d\'água (.ttf/.otf), padrão: fonts\ABeeZee-Regular.otf')
    parser.add_argument("--fonte-titulo", default=None, help=r'Fonte do título (.ttf/.otf), padrão: fonts\Compact-Regular.ttf')
    parser.add_argument("--logo", default=None, help=r'Imagem opcional antes da marca d\'água, padrão: logo\1.png (só usa se existir)')
    parser.add_argument("--fundo", default=None, help=r'Vídeo de fundo (em vez de preto), ex: fundos\5.mp4 — roda em loop e cobre o canvas sem esticar')
    parser.add_argument("--tamanho-marca", type=int, default=None, help=f"Tamanho da fonte da marca d'água em px (padrão: {MARCA_DAGUA_TAMANHO})")
    parser.add_argument("--tamanho-titulo", type=int, default=None, help=f"Tamanho da fonte do título em px (padrão: {TITULO_TAMANHO})")
    parser.add_argument("--escala-logo", type=float, default=None, help=f"Quanto o logo fica maior que a altura do texto da marca (padrão: {LOGO_ESCALA}x)")
    parser.add_argument("--escala-emoji", type=float, default=None, help=f"Quanto o emoji fica maior que o texto ao redor (padrão: {EMOJI_ESCALA}x)")
    args = parser.parse_args()

    pasta_video = montar_pasta_do_video(args.url)
    print(f"      Pasta deste vídeo: {pasta_video}")

    video_original = baixar_video(args.url, pasta_video)
    audio = extrair_audio(video_original)
    legenda = transcrever_audio(audio)
    output_final = str(pasta_video / "final.mp4")
    montar_video_final(
        video_original, legenda, output_path=output_final,
        titulo=args.titulo, marca_dagua=args.marca,
        fonte_marca=getattr(args, "fonte_marca"), fonte_titulo=getattr(args, "fonte_titulo"),
        logo=args.logo, fundo_video=args.fundo,
        tamanho_marca=getattr(args, "tamanho_marca"), tamanho_titulo=getattr(args, "tamanho_titulo"),
        escala_logo=getattr(args, "escala_logo"), escala_emoji=getattr(args, "escala_emoji"),
    )


if __name__ == "__main__":
    main()