"""
Base compartilhada por downloaders que usam yt-dlp
----------------------------------------------------
Instagram, Twitter/X e TikTok baixam do mesmo jeito (yt-dlp resolve tudo),
só muda o link. Em vez de repetir o código 3 vezes, cada módulo de rede
social chama a função baixar_com_ytdlp() daqui.

Isso NÃO é uma fonte por si só (não tem entrada em FONTES_SUPORTADAS) —
é só a "engine" usada por instagram.py, twitter.py e tiktok.py.
"""
from pathlib import Path

from ._utils import HEADERS_PADRAO


def verificar_ytdlp() -> bool:
    """Confere se o pacote 'yt-dlp' está instalado."""
    try:
        import yt_dlp  # noqa: F401
        return True
    except ImportError:
        return False


def baixar_com_ytdlp(url: str, pasta_destino: Path,
                      cookies_path: str | None = None,
                      headers: dict | None = None) -> str:
    """Baixa qualquer vídeo suportado pelo yt-dlp e salva como 'original.mp4'
    dentro de pasta_destino.

    Args:
        url: link do vídeo/post.
        pasta_destino: pasta onde salvar (já deve existir).
        cookies_path: caminho opcional pra um arquivo de cookies exportado do
            navegador (necessário pra conteúdo privado/restrito de login).
        headers: cabeçalhos HTTP extras; usa HEADERS_PADRAO se não informado.

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    if not verificar_ytdlp():
        raise RuntimeError(
            "O pacote 'yt-dlp' não está instalado. Instale com: pip install yt-dlp"
        )

    import yt_dlp

    pasta_destino = Path(pasta_destino)
    pasta_destino.mkdir(parents=True, exist_ok=True)

    # outtmpl com "%(ext)s": o yt-dlp escolhe a extensão intermediária de
    # cada stream baixado, mas o merge_output_format="mp4" abaixo garante
    # que o arquivo final sempre vira "original.mp4".
    saida_template = str(pasta_destino / "original.%(ext)s")

    opcoes = {
        "outtmpl": saida_template,
        "format": "bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
        "http_headers": headers or HEADERS_PADRAO,
        "noplaylist": True,
        "quiet": False,
        "no_warnings": False,
    }
    if cookies_path:
        opcoes["cookiefile"] = cookies_path

    try:
        with yt_dlp.YoutubeDL(opcoes) as ydl:
            ydl.download([url])
    except Exception as e:
        raise RuntimeError(
            f"Erro ao baixar com yt-dlp: {e}\n"
            "Dicas:\n"
            "  - Confira se o link é público.\n"
            "  - Tente atualizar o yt-dlp: pip install -U yt-dlp\n"
            "  - Se o conteúdo for privado/restrito, exporte os cookies do seu "
            "navegador e passe o caminho pelo parâmetro cookies_path.\n"
            "    Veja: https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp"
        ) from e

    caminho_final = pasta_destino / "original.mp4"
    if not caminho_final.exists():
        raise RuntimeError(
            f"yt-dlp terminou sem erro, mas não encontrei '{caminho_final}'. "
            "Confira o conteúdo da pasta — pode ter salvo com outra extensão."
        )
    return str(caminho_final)
