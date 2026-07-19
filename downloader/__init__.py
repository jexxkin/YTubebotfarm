"""
Pacote downloader
==================
Cada módulo aqui implementa o download do vídeo "cru" de UMA fonte
específica, sempre seguindo o mesmo contrato:

    baixar_video_<fonte>(url: str, pasta_destino: Path, ...) -> str

Recebe a URL e uma pasta que já existe (normalmente criada pelo pipeline
principal como downloads/<data>/<dominio>/<id>/), salva o vídeo baixado
como "original.mp4" dentro dela, e devolve o caminho desse arquivo.

Fontes disponíveis agora: Kwai, Instagram, Twitter/X, TikTok.
Veja o README.md desta pasta pra detalhes de cada uma (bibliotecas,
argumentos, etc.).

Pra adicionar uma fonte nova:
    1. Crie downloader/<fonte>.py com uma função baixar_video_<fonte>(url,
       pasta_destino) -> str, seguindo o contrato acima.
    2. Importe essa função aqui embaixo e registre o(s) domínio(s) dela em
       FONTES_SUPORTADAS.
Nada mais no pipeline principal precisa mudar.
"""
from pathlib import Path
from urllib.parse import urlparse

from .kwai import baixar_video_kwai
from .instagram import baixar_video_instagram
from .twitter import baixar_video_twitter
from .tiktok import baixar_video_tiktok

FONTES_SUPORTADAS = {
    "kwai.com": baixar_video_kwai,
    "instagram.com": baixar_video_instagram,
    "twitter.com": baixar_video_twitter,
    "x.com": baixar_video_twitter,
    "tiktok.com": baixar_video_tiktok,
}


def obter_dominio(url: str) -> str:
    """Extrai o domínio 'limpo' do link, ex: https://www.tiktok.com/... -> tiktok.com."""
    netloc = urlparse(url).netloc.split(":")[0]
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc or "dominio_desconhecido"


def baixar_video(url: str, pasta_destino: Path) -> str:
    """Escolhe o downloader certo com base no domínio do link e baixa o vídeo cru.

    Args:
        url: link do vídeo (qualquer fonte registrada em FONTES_SUPORTADAS).
        pasta_destino: pasta onde o vídeo cru deve ser salvo (já deve existir).

    Returns:
        Caminho (string) do arquivo "original.mp4" salvo.
    """
    dominio = obter_dominio(url)
    baixador = FONTES_SUPORTADAS.get(dominio)
    if baixador is None:
        raise RuntimeError(
            f"Fonte '{dominio}' ainda não é suportada. "
            f"Fontes disponíveis no momento: {', '.join(sorted(set(FONTES_SUPORTADAS)))}"
        )
    return baixador(url, pasta_destino)


__all__ = [
    "baixar_video_kwai",
    "baixar_video_instagram",
    "baixar_video_twitter",
    "baixar_video_tiktok",
    "baixar_video",
    "obter_dominio",
    "FONTES_SUPORTADAS",
]
