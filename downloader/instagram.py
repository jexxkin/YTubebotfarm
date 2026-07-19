"""
Downloader do Instagram (Reels/posts com vídeo)
------------------------------------------------
Baixa usando yt-dlp, que já sabe resolver os links do Instagram sozinho.

Bibliotecas usadas: yt-dlp
Requisitos externos: ffmpeg instalado e no PATH (necessário pro yt-dlp juntar
vídeo + áudio quando eles vêm em streams separados).
"""
from pathlib import Path

from ._ytdlp_base import baixar_com_ytdlp


def baixar_video_instagram(url: str, pasta_destino: Path,
                            cookies_path: str | None = None) -> str:
    """Baixa um Reel/post de vídeo do Instagram e salva como 'original.mp4'
    dentro de pasta_destino.

    Args:
        url: link do Reel/post, ex: "https://www.instagram.com/reel/xxxx/".
        pasta_destino: pasta onde salvar (já deve existir).
        cookies_path: opcional, caminho de um arquivo de cookies exportado do
            navegador — só é necessário se o conteúdo for privado/restrito.

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    print(f"[Instagram] Baixando: {url}")
    caminho = baixar_com_ytdlp(url, pasta_destino, cookies_path=cookies_path)
    print(f"[Instagram] ✓ Salvo em: {caminho}")
    return caminho
