"""
Downloader do Twitter / X
--------------------------
Baixa usando yt-dlp, que já sabe resolver os links de tweets/posts do
Twitter (twitter.com) e do X (x.com) sozinho.

Bibliotecas usadas: yt-dlp
Requisitos externos: ffmpeg instalado e no PATH.
"""
from pathlib import Path

from ._ytdlp_base import baixar_com_ytdlp


def baixar_video_twitter(url: str, pasta_destino: Path,
                          cookies_path: str | None = None) -> str:
    """Baixa o vídeo de um tweet/post do Twitter (X) e salva como
    'original.mp4' dentro de pasta_destino.

    Args:
        url: link do tweet, ex: "https://x.com/usuario/status/1234567890".
        pasta_destino: pasta onde salvar (já deve existir).
        cookies_path: opcional, caminho de um arquivo de cookies exportado do
            navegador — só é necessário se o conteúdo for privado/restrito.

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    print(f"[Twitter/X] Baixando: {url}")
    caminho = baixar_com_ytdlp(url, pasta_destino, cookies_path=cookies_path)
    print(f"[Twitter/X] ✓ Salvo em: {caminho}")
    return caminho
