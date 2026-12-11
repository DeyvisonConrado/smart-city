"""Partes comuns dos scripts de backup (Entrega 2, seção 10).

Toda credencial vem do ambiente; nada é impresso por inteiro nos logs.

Variáveis:
  DATABASE_URL            banco de origem (backup) — nunca o destino de uma restauração
  BACKUP_S3_BUCKET        bucket de destino (com Object Lock, ver docs/pendencias-manuais.md)
  BACKUP_S3_PREFIX        prefixo dentro do bucket (padrão: resolveai/)
  BACKUP_S3_ENDPOINT_URL  endpoint S3 compatível (Backblaze B2, R2, MinIO); vazio = AWS S3
  AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_DEFAULT_REGION  credenciais do bucket
  BACKUP_AGE_RECIPIENT    chave PÚBLICA do age (age1...) usada para criptografar
  BACKUP_AGE_IDENTITY_FILE  arquivo com a chave PRIVADA do age (só na verificação/restauração)
  HEALTHCHECKS_URL        opcional: URL de ping (Healthchecks.io) ao fim do backup
"""
import os
import shutil
import subprocess  # nosec B404 - só comandos fixos (pg_dump, age, pg_restore), sem shell
import urllib.request
from urllib.parse import urlsplit


class ErroBackup(RuntimeError):
    pass


def variavel(nome: str, obrigatoria: bool = True, padrao: str | None = None) -> str | None:
    valor = (os.getenv(nome) or '').strip() or padrao
    if obrigatoria and not valor:
        raise ErroBackup(f'Variável de ambiente obrigatória ausente: {nome}')
    return valor


def exigir_programa(nome: str) -> str:
    caminho = shutil.which(nome)
    if not caminho:
        raise ErroBackup(f'Programa não encontrado no PATH: {nome}')
    return caminho


def executar(comando: list[str], **kwargs) -> subprocess.CompletedProcess:
    """Executa sem shell; em erro, mostra só o código e o fim do stderr (sem credenciais)."""
    resultado = subprocess.run(comando, capture_output=True, text=True, check=False, **kwargs)  # nosec B603
    if resultado.returncode != 0:
        detalhe = (resultado.stderr or '').strip().splitlines()[-1:] or ['']
        raise ErroBackup(f'{os.path.basename(comando[0])} falhou (código {resultado.returncode}): {detalhe[0][:200]}')
    return resultado


def descrever_banco(url: str) -> str:
    """host/banco sem usuário nem senha, para logs."""
    partes = urlsplit(url)
    return f'{partes.hostname or "?"}/{partes.path.lstrip("/") or "?"}'


def mesmo_banco(url_a: str, url_b: str) -> bool:
    a, b = urlsplit(url_a), urlsplit(url_b)
    return (a.hostname, a.port or 5432, a.path.rstrip('/')) == (b.hostname, b.port or 5432, b.path.rstrip('/'))


def cliente_s3():
    import boto3  # importado só aqui: a API não depende do boto3
    endpoint = variavel('BACKUP_S3_ENDPOINT_URL', obrigatoria=False)
    return boto3.client('s3', endpoint_url=endpoint or None)


def prefixo() -> str:
    valor = variavel('BACKUP_S3_PREFIX', obrigatoria=False, padrao='resolveai/')
    return valor if valor.endswith('/') else valor + '/'


def ping_healthchecks(sufixo: str = '') -> None:
    url = variavel('HEALTHCHECKS_URL', obrigatoria=False)
    if not url or not url.startswith('https://'):
        return
    try:
        with urllib.request.urlopen(url.rstrip('/') + sufixo, timeout=10):  # nosec B310 - https validado
            pass
    except Exception:  # o ping é aviso, não pode derrubar o backup
        pass
