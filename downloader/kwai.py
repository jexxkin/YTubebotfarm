"""
Downloader do Kwai
------------------
Baixa o vídeo "cru" a partir de um link do Kwai, lendo o JSON embutido na
tag <script id="VideoObject"> da própria página (não usa yt-dlp aqui,
porque o Kwai expõe o link direto do vídeo nesse JSON).

Bibliotecas usadas: requests, beautifulsoup4
"""
import json
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

from ._utils import HEADERS_PADRAO, tem_audio


def baixar_video_kwai(url: str, pasta_destino: Path) -> str:
    """Baixa o vídeo do Kwai e salva como 'original.mp4' dentro de pasta_destino.

    Args:
        url: link do vídeo no Kwai, ex: "https://www.kwai.com/@user/video/xxxx".
        pasta_destino: pasta onde o vídeo cru deve ser salvo (já deve existir).

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    pasta_destino = Path(pasta_destino)
    pasta_destino.mkdir(parents=True, exist_ok=True)

    print(f"[Kwai] Acessando o link: {url}")
    response = requests.get(url, headers=HEADERS_PADRAO)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")
    script_tag = soup.find("script", id="VideoObject")
    if not script_tag:
        raise RuntimeError("Não achei a tag <script id='VideoObject'> no HTML.")

    video_data = json.loads(script_tag.string)

    name_completo = video_data.get("name", "video")
    match = re.match(r"^.*?\)", name_completo)
    name = match.group(0) if match else name_completo

    content_url = video_data.get("contentUrl")
    if not content_url:
        raise RuntimeError("contentUrl não encontrado no JSON do vídeo.")

    nome_seguro = re.sub(r'[\\/*?:"<>|]', "", name)
    nome_seguro = re.sub(r'[^\x00-\x7F]+', "", nome_seguro)
    nome_seguro = re.sub(r"\s+", " ", nome_seguro).strip() or "video_kwai"

    caminho_video = str(pasta_destino / "original.mp4")

    print(f"[Kwai] Título detectado: {nome_seguro}")
    print(f"[Kwai] Baixando vídeo -> {caminho_video}")
    with requests.get(content_url, headers=HEADERS_PADRAO, stream=True) as r:
        r.raise_for_status()
        with open(caminho_video, "wb") as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)

    print("[Kwai] Download concluído.")

    if tem_audio(caminho_video):
        print("[Kwai] ✓ O vídeo baixado TEM faixa de áudio original.")
    else:
        print(
            "[Kwai] ⚠️  O vídeo baixado NÃO TEM faixa de áudio! Isso vem direto do "
            "arquivo servido pelo Kwai (contentUrl) — não é algo recuperável depois. "
            "Se o vídeo original no app/site tem som, pode ser que o CDN tenha "
            "servido só o stream de vídeo dessa vez; tente baixar de novo ou "
            "testar outro link para comparar."
        )

    return caminho_video
