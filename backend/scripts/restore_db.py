"""Restauração (seção 10.5): sempre em um banco NOVO, depois de verificar o backup.

Uso:
  python -m scripts.restore_db --manifesto /tmp/bkp/db-...manifest.json \\
      --destino "postgresql://usuario:senha@host:5432/resolveai_restaurado"

Regras de segurança (o script recusa e sai com erro):
  - o destino não pode ser o mesmo banco de DATABASE_URL (produção);
  - o destino precisa estar vazio (nenhuma tabela no schema public);
  - o backup precisa passar na verificação completa (SHA-256, decriptação, pg_restore --list).

Depois de conferir os dados no banco novo, aponte DATABASE_URL para ele no Render.
"""
import argparse
import logging
import os
import sys
import tempfile

from scripts.backup_comum import ErroBackup, descrever_banco, executar, exigir_programa, mesmo_banco, variavel
from scripts.verify_backups import verificar_local
from utils.backup_integrity import ler_manifesto

logger = logging.getLogger('backup')


def validar_destino(destino: str) -> None:
    if not destino.startswith(('postgresql://', 'postgres://')):
        raise ErroBackup('O destino deve ser uma URL PostgreSQL.')
    producao = os.getenv('DATABASE_URL')
    if producao and mesmo_banco(destino, producao):
        raise ErroBackup('O destino é o mesmo banco de DATABASE_URL. Restaure sempre em um banco novo.')


def destino_vazio(destino: str) -> bool:
    psql = exigir_programa('psql')
    resultado = executar([psql, '--no-psqlrc', '--tuples-only', '--no-align', f'--dbname={destino}', '--command',
                          "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"])
    return resultado.stdout.strip() == '0'


def restaurar(caminho_manifesto: str, destino: str) -> None:
    validar_destino(destino)
    problemas = verificar_local(caminho_manifesto)
    if problemas:
        raise ErroBackup('Backup reprovado na verificação: ' + '; '.join(problemas))
    if not destino_vazio(destino):
        raise ErroBackup('O banco de destino não está vazio. Crie um banco novo para a restauração.')

    identidade = variavel('BACKUP_AGE_IDENTITY_FILE')
    age = exigir_programa('age')
    pg_restore = exigir_programa('pg_restore')
    pasta = os.path.dirname(os.path.abspath(caminho_manifesto))
    cifrado = next(i['nome'] for i in ler_manifesto(caminho_manifesto)['arquivos'] if i['nome'].endswith('.age'))
    with tempfile.TemporaryDirectory(prefix='resolveai-restore-') as temp:
        claro = os.path.join(temp, cifrado[:-4])
        executar([age, '--decrypt', '--identity', identidade, '--output', claro, os.path.join(pasta, cifrado)])
        logger.info('Restaurando em %s', descrever_banco(destino))
        executar([pg_restore, '--no-owner', '--no-privileges', '--exit-on-error', f'--dbname={destino}', claro])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='Restaura um backup verificado em um banco NOVO.')
    parser.add_argument('--manifesto', required=True, help='Manifesto do backup (já baixado).')
    parser.add_argument('--destino', required=True, help='URL do banco NOVO e vazio.')
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    try:
        restaurar(args.manifesto, args.destino)
    except ErroBackup as erro:
        logger.error('Restauração cancelada: %s', erro)
        return 1
    logger.info('Restauração concluída. Confira os dados antes de trocar DATABASE_URL.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
