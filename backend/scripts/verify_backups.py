"""Verificação de backups (seção 10.4): existência, SHA-256, decriptação e pg_restore --list.

Uso (Cron Job semanal):   python -m scripts.verify_backups            # o mais recente do bucket
Arquivos locais:          python -m scripts.verify_backups --local /tmp/bkp/db-...manifest.json

Precisa de BACKUP_AGE_IDENTITY_FILE (chave privada). Nada é restaurado aqui.
"""
import argparse
import logging
import os
import sys
import tempfile

from scripts.backup_comum import ErroBackup, cliente_s3, executar, exigir_programa, ping_healthchecks, prefixo, variavel
from utils.backup_integrity import ManifestoInvalido, ler_manifesto, verificar_arquivos

logger = logging.getLogger('backup')


def verificar_local(caminho_manifesto: str, pasta_trabalho: str | None = None) -> list[str]:
    """Confere um backup já baixado. Retorna a lista de problemas (vazia = backup bom)."""
    try:
        manifesto = ler_manifesto(caminho_manifesto)
    except ManifestoInvalido as erro:
        return [str(erro)]
    pasta = os.path.dirname(os.path.abspath(caminho_manifesto))

    # 1 e 2: existência, tamanho e SHA-256
    problemas = verificar_arquivos(manifesto, pasta)
    if problemas:
        return problemas

    # 3 e 4: decripta num diretório temporário e lista o conteúdo com pg_restore
    identidade = variavel('BACKUP_AGE_IDENTITY_FILE')
    age = exigir_programa('age')
    pg_restore = exigir_programa('pg_restore')
    with tempfile.TemporaryDirectory(prefix='resolveai-verif-', dir=pasta_trabalho) as temp:
        for item in manifesto['arquivos']:
            if not item['nome'].endswith('.age'):
                continue
            claro = os.path.join(temp, item['nome'][:-4])
            try:
                executar([age, '--decrypt', '--identity', identidade, '--output', claro, os.path.join(pasta, item['nome'])])
                lista = executar([pg_restore, '--list', claro])
            except ErroBackup as erro:
                problemas.append(f"{item['nome']}: {erro}")
                continue
            if 'TABLE' not in lista.stdout:
                problemas.append(f"{item['nome']}: pg_restore --list não encontrou tabelas")
    return problemas


def baixar_mais_recente(pasta: str) -> str:
    bucket = variavel('BACKUP_S3_BUCKET')
    s3 = cliente_s3()
    resposta = s3.list_objects_v2(Bucket=bucket, Prefix=prefixo())
    manifestos = sorted(o['Key'] for o in resposta.get('Contents', []) if o['Key'].endswith('.manifest.json'))
    if not manifestos:
        raise ErroBackup('Nenhum backup encontrado no bucket.')
    chave_manifesto = manifestos[-1]
    local_manifesto = os.path.join(pasta, os.path.basename(chave_manifesto))
    s3.download_file(bucket, chave_manifesto, local_manifesto)
    for item in ler_manifesto(local_manifesto)['arquivos']:
        s3.download_file(bucket, prefixo() + item['nome'], os.path.join(pasta, item['nome']))
    return local_manifesto


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Verifica a integridade do backup mais recente.')
    parser.add_argument('--local', help='Manifesto de um backup já baixado.')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

    try:
        if args.local:
            problemas = verificar_local(args.local)
            nome = os.path.basename(args.local)
        else:
            with tempfile.TemporaryDirectory(prefix='resolveai-download-') as pasta:
                manifesto = baixar_mais_recente(pasta)
                nome = os.path.basename(manifesto)
                problemas = verificar_local(manifesto)
    except (ErroBackup, ManifestoInvalido) as erro:
        problemas, nome = [str(erro)], '?'

    if problemas:
        for problema in problemas:
            logger.error('Backup %s com problema: %s', nome, problema)
        ping_healthchecks('/fail')
        return 1
    logger.info('Backup %s íntegro: SHA-256, decriptação e pg_restore --list ok.', nome)
    ping_healthchecks()
    return 0


if __name__ == '__main__':
    sys.exit(main())
