"""Integridade dos backups (Entrega 2, seções 10.2 a 10.5): SHA-256 e manifesto.

O manifesto acompanha cada backup no bucket e é conferido antes de qualquer restauração.
Formato (JSON):

    {
      "versao": 1,
      "criado_em": "2026-12-11T03:00:00+00:00",
      "origem": "resolveai-api",
      "arquivos": [
        {"nome": "db-20261211T030000Z.dump.age", "tamanho": 12345, "sha256": "ab12..."}
      ]
    }
"""
import hashlib
import json
import os
from datetime import datetime, timezone

VERSAO_MANIFESTO = 1
_BLOCO = 1024 * 1024


class ManifestoInvalido(ValueError):
    """Manifesto ausente, malformado ou que não confere com os arquivos."""


def sha256_arquivo(caminho: str) -> str:
    """SHA-256 (hex) do arquivo, lido em blocos (serve para dumps grandes)."""
    resumo = hashlib.sha256()
    with open(caminho, 'rb') as arquivo:
        for bloco in iter(lambda: arquivo.read(_BLOCO), b''):
            resumo.update(bloco)
    return resumo.hexdigest()


def gerar_manifesto(caminhos: list[str], origem: str = 'resolveai-api', agora: datetime | None = None) -> dict:
    agora = agora or datetime.now(timezone.utc)
    return {
        'versao': VERSAO_MANIFESTO,
        'criado_em': agora.isoformat(),
        'origem': origem,
        'arquivos': [
            {'nome': os.path.basename(c), 'tamanho': os.path.getsize(c), 'sha256': sha256_arquivo(c)}
            for c in caminhos
        ],
    }


def salvar_manifesto(manifesto: dict, caminho: str) -> str:
    with open(caminho, 'w', encoding='utf-8') as arquivo:
        json.dump(manifesto, arquivo, ensure_ascii=False, indent=2, sort_keys=True)
    return caminho


def ler_manifesto(caminho: str) -> dict:
    try:
        with open(caminho, encoding='utf-8') as arquivo:
            manifesto = json.load(arquivo)
    except (OSError, json.JSONDecodeError) as erro:
        raise ManifestoInvalido(f'Manifesto ilegível: {erro.__class__.__name__}') from erro
    validar_estrutura(manifesto)
    return manifesto


def validar_estrutura(manifesto: dict) -> None:
    if not isinstance(manifesto, dict) or manifesto.get('versao') != VERSAO_MANIFESTO:
        raise ManifestoInvalido('Versão do manifesto não suportada.')
    arquivos = manifesto.get('arquivos')
    if not isinstance(arquivos, list) or not arquivos:
        raise ManifestoInvalido('Manifesto sem arquivos.')
    for item in arquivos:
        if not isinstance(item, dict) or not {'nome', 'tamanho', 'sha256'} <= set(item):
            raise ManifestoInvalido('Entrada do manifesto incompleta.')
        if os.path.basename(item['nome']) != item['nome']:
            raise ManifestoInvalido('Nome de arquivo com caminho no manifesto.')
        if len(str(item['sha256'])) != 64:
            raise ManifestoInvalido('SHA-256 com tamanho inválido no manifesto.')


def verificar_arquivos(manifesto: dict, pasta: str) -> list[str]:
    """Confere existência, tamanho e SHA-256 de cada arquivo. Retorna a lista de problemas (vazia = ok)."""
    validar_estrutura(manifesto)
    problemas = []
    for item in manifesto['arquivos']:
        caminho = os.path.join(pasta, item['nome'])
        if not os.path.isfile(caminho):
            problemas.append(f"{item['nome']}: arquivo ausente")
            continue
        if os.path.getsize(caminho) != item['tamanho']:
            problemas.append(f"{item['nome']}: tamanho diferente do manifesto")
            continue
        if sha256_arquivo(caminho) != item['sha256']:
            problemas.append(f"{item['nome']}: SHA-256 não confere")
    return problemas
