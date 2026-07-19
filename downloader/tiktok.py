"""
Downloader do TikTok
---------------------
Baixa usando yt-dlp, que já sabe resolver os links do TikTok sozinho
(inclusive sem marca d'água, na maioria dos casos).

Bibliotecas usadas: yt-dlp
Requisitos externos: ffmpeg instalado e no PATH.
"""
from pathlib import Path

from ._ytdlp_base import baixar_com_ytdlp


def baixar_video_tiktok(url: str, pasta_destino: Path,
                         cookies_path: str | None = None) -> str:
    """Baixa um vídeo do TikTok e salva como 'original.mp4' dentro de
    pasta_destino.

    Args:
        url: link do vídeo, ex: "https://www.tiktok.com/@user/video/xxxx".
        pasta_destino: pasta onde salvar (já deve existir).
        cookies_path: opcional, caminho de um arquivo de cookies exportado do
            navegador — só é necessário se o conteúdo for privado/restrito.

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    print(f"[TikTok] Baixando: {url}")
    caminho = baixar_com_ytdlp(url, pasta_destino, cookies_path=cookies_path)
    print(f"[TikTok] ✓ Salvo em: {caminho}")
    return caminho
