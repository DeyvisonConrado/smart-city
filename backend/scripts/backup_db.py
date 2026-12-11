"""Backup do PostgreSQL (seção 10.2): pg_dump -Fc -> age -> SHA-256 -> manifesto -> bucket S3.

Uso (Cron Job do Render, diário):   python -m scripts.backup_db
Teste sem enviar ao bucket:          python -m scripts.backup_db --sem-upload --saida /tmp/bkp

NÃO rode contra produção a partir da sua máquina: o Cron Job do Render tem as variáveis.
O dump em texto claro nunca sai do diretório temporário e é apagado no fim.
"""
import argparse
import logging
import os
import sys
import tempfile
from datetime import datetime, timezone

from scripts.backup_comum import (
    ErroBackup, cliente_s3, descrever_banco, executar, exigir_programa, ping_healthchecks, prefixo, variavel,
)
from utils.backup_integrity import gerar_manifesto, salvar_manifesto

logger = logging.getLogger('backup')


def nome_base(agora: datetime) -> str:
    return f"db-{agora.strftime('%Y%m%dT%H%M%SZ')}"


def criar_backup(pasta: str, agora: datetime | None = None) -> tuple[str, str]:
    """Gera o dump criptografado e o manifesto em `pasta`. Retorna (arquivo .age, manifesto)."""
    agora = agora or datetime.now(timezone.utc)
    database_url = variavel('DATABASE_URL')
    destinatario = variavel('BACKUP_AGE_RECIPIENT')
    if not destinatario.startswith('age1'):
        raise ErroBackup('BACKUP_AGE_RECIPIENT deve ser uma chave pública age (age1...).')
    pg_dump = exigir_programa('pg_dump')
    age = exigir_programa('age')

    base = nome_base(agora)
    dump = os.path.join(pasta, f'{base}.dump')
    cifrado = f'{dump}.age'
    try:
        logger.info('Gerando dump de %s', descrever_banco(database_url))
        # Formato custom (-Fc): comprimido e restaurável seletivamente com pg_restore.
        executar([pg_dump, '--format=custom', '--no-owner', '--no-privileges', f'--file={dump}', f'--dbname={database_url}'])
        executar([age, '--encrypt', '--recipient', destinatario, '--output', cifrado, dump])
    finally:
        if os.path.exists(dump):
            os.remove(dump)  # o texto claro nunca fica no disco

    manifesto = salvar_manifesto(gerar_manifesto([cifrado], agora=agora), os.path.join(pasta, f'{base}.manifest.json'))
    return cifrado, manifesto


def enviar(caminhos: list[str]) -> None:
    bucket = variavel('BACKUP_S3_BUCKET')
    s3 = cliente_s3()
    for caminho in caminhos:
        chave = prefixo() + os.path.basename(caminho)
        s3.upload_file(caminho, bucket, chave)
        logger.info('Enviado: s3://%s/%s', bucket, chave)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Backup criptografado do PostgreSQL do ResolveAí.')
    parser.add_argument('--sem-upload', action='store_true', help='Só gera os arquivos localmente.')
    parser.add_argument('--saida', help='Pasta para manter os arquivos (padrão: temporária, apagada no fim).')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

    try:
        if args.saida:
            os.makedirs(args.saida, exist_ok=True)
            arquivos = criar_backup(args.saida)
            if not args.sem_upload:
                enviar(list(arquivos))
        else:
            with tempfile.TemporaryDirectory(prefix='resolveai-backup-') as pasta:
                arquivos = criar_backup(pasta)
                if not args.sem_upload:
                    enviar(list(arquivos))
    except ErroBackup as erro:
        logger.error('Backup falhou: %s', erro)
        ping_healthchecks('/fail')
        return 1
    ping_healthchecks()
    logger.info('Backup concluído: %s', ', '.join(os.path.basename(a) for a in arquivos))
    return 0


if __name__ == '__main__':
    sys.exit(main())
