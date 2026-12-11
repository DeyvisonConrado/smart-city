"""Backup (Entrega 2, seções 10.2 a 10.5): integridade e travas de segurança dos scripts.

Nenhum teste fala com banco, bucket ou programa externo.
"""
import hashlib
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

import apoio_testes  # noqa: F401
from scripts import backup_comum, backup_db, restore_db, verify_backups
from utils.backup_integrity import (
    ManifestoInvalido, gerar_manifesto, ler_manifesto, salvar_manifesto, sha256_arquivo, verificar_arquivos,
)


class IntegridadeTestCase(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp(prefix='resolveai-bkp-teste-')
        self.arquivo = os.path.join(self.pasta, 'db-20261211T030000Z.dump.age')
        with open(self.arquivo, 'wb') as f:
            f.write(b'conteudo cifrado de teste' * 1000)

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def _manifesto(self):
        caminho = os.path.join(self.pasta, 'db-20261211T030000Z.manifest.json')
        salvar_manifesto(gerar_manifesto([self.arquivo], agora=datetime(2026, 12, 11, 3, tzinfo=timezone.utc)), caminho)
        return caminho

    def test_sha256_igual_ao_hashlib(self):
        with open(self.arquivo, 'rb') as f:
            esperado = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(sha256_arquivo(self.arquivo), esperado)

    def test_manifesto_tem_nome_tamanho_e_hash(self):
        manifesto = ler_manifesto(self._manifesto())
        self.assertEqual(manifesto['versao'], 1)
        self.assertEqual(manifesto['criado_em'], '2026-12-11T03:00:00+00:00')
        item = manifesto['arquivos'][0]
        self.assertEqual(item['nome'], 'db-20261211T030000Z.dump.age')
        self.assertEqual(item['tamanho'], os.path.getsize(self.arquivo))
        self.assertEqual(item['sha256'], sha256_arquivo(self.arquivo))

    def test_backup_integro_nao_tem_problemas(self):
        self.assertEqual(verificar_arquivos(ler_manifesto(self._manifesto()), self.pasta), [])

    def test_detecta_arquivo_adulterado(self):
        manifesto = ler_manifesto(self._manifesto())
        with open(self.arquivo, 'r+b') as f:
            f.write(b'X')  # mesmo tamanho, conteúdo diferente
        self.assertEqual(verificar_arquivos(manifesto, self.pasta), ['db-20261211T030000Z.dump.age: SHA-256 não confere'])

    def test_detecta_arquivo_ausente_e_truncado(self):
        manifesto = ler_manifesto(self._manifesto())
        with open(self.arquivo, 'ab') as f:
            f.write(b'!')
        self.assertIn('tamanho diferente', verificar_arquivos(manifesto, self.pasta)[0])
        os.remove(self.arquivo)
        self.assertIn('arquivo ausente', verificar_arquivos(manifesto, self.pasta)[0])

    def test_manifesto_malformado_ou_com_caminho_e_recusado(self):
        caminho = os.path.join(self.pasta, 'ruim.manifest.json')
        for conteudo in ('nao e json', json.dumps({'versao': 99, 'arquivos': []}),
                         json.dumps({'versao': 1, 'arquivos': [{'nome': '../../etc/passwd', 'tamanho': 1, 'sha256': 'a' * 64}]})):
            with open(caminho, 'w', encoding='utf-8') as f:
                f.write(conteudo)
            with self.assertRaises(ManifestoInvalido):
                ler_manifesto(caminho)

    def test_verificacao_para_antes_de_decriptar_se_o_hash_falha(self):
        caminho = self._manifesto()
        with open(self.arquivo, 'r+b') as f:
            f.write(b'X')
        with mock.patch.object(verify_backups, 'executar') as executar:
            problemas = verify_backups.verificar_local(caminho)
        self.assertEqual(len(problemas), 1)
        executar.assert_not_called()


class TravasDosScriptsTestCase(unittest.TestCase):
    def test_restauracao_recusa_o_banco_de_producao(self):
        with mock.patch.dict(os.environ, {'DATABASE_URL': 'postgresql://app:segredo@db.render.com:5432/resolveai'}):
            with self.assertRaises(backup_comum.ErroBackup) as ctx:
                restore_db.validar_destino('postgresql://outro:x@db.render.com/resolveai')
        self.assertIn('banco novo', str(ctx.exception))

    def test_restauracao_aceita_banco_diferente(self):
        with mock.patch.dict(os.environ, {'DATABASE_URL': 'postgresql://app:segredo@db.render.com:5432/resolveai'}):
            restore_db.validar_destino('postgresql://app:segredo@db.render.com:5432/resolveai_restaurado')

    def test_restauracao_nao_prossegue_com_backup_reprovado(self):
        with mock.patch.object(restore_db, 'verificar_local', return_value=['SHA-256 não confere']), \
                mock.patch.object(restore_db, 'destino_vazio') as vazio, \
                mock.patch.dict(os.environ, {'DATABASE_URL': ''}):
            with self.assertRaises(backup_comum.ErroBackup):
                restore_db.restaurar('x.manifest.json', 'postgresql://u:p@h/novo')
        vazio.assert_not_called()

    def test_restauracao_recusa_destino_com_tabelas(self):
        with mock.patch.object(restore_db, 'verificar_local', return_value=[]), \
                mock.patch.object(restore_db, 'destino_vazio', return_value=False), \
                mock.patch.dict(os.environ, {'DATABASE_URL': ''}):
            with self.assertRaises(backup_comum.ErroBackup) as ctx:
                restore_db.restaurar('x.manifest.json', 'postgresql://u:p@h/novo')
        self.assertIn('não está vazio', str(ctx.exception))

    def test_descricao_do_banco_nao_mostra_credenciais(self):
        texto = backup_comum.descrever_banco('postgresql://app:senha-super-secreta@db.exemplo:5432/resolveai')
        self.assertEqual(texto, 'db.exemplo/resolveai')

    def test_backup_exige_chave_publica_age(self):
        with mock.patch.dict(os.environ, {'DATABASE_URL': 'postgresql://u:p@h/db', 'BACKUP_AGE_RECIPIENT': 'chave-privada-por-engano'}):
            with self.assertRaises(backup_comum.ErroBackup):
                backup_db.criar_backup(tempfile.gettempdir())

    def test_backup_remove_o_dump_em_texto_claro(self):
        pasta = tempfile.mkdtemp(prefix='resolveai-bkp-')
        self.addCleanup(shutil.rmtree, pasta, True)

        def falso_executar(comando, **kwargs):
            if 'pg_dump' in comando[0]:
                destino = next(a for a in comando if a.startswith('--file=')).split('=', 1)[1]
                open(destino, 'wb').write(b'dump claro')
            else:  # age
                open(comando[comando.index('--output') + 1], 'wb').write(b'cifrado')

        ambiente = {'DATABASE_URL': 'postgresql://u:p@h/db', 'BACKUP_AGE_RECIPIENT': 'age1' + 'q' * 58}
        with mock.patch.dict(os.environ, ambiente), \
                mock.patch.object(backup_db, 'exigir_programa', side_effect=lambda n: n), \
                mock.patch.object(backup_db, 'executar', side_effect=falso_executar):
            cifrado, manifesto = backup_db.criar_backup(pasta, agora=datetime(2026, 12, 11, 3, tzinfo=timezone.utc))
        self.assertEqual(sorted(os.listdir(pasta)), ['db-20261211T030000Z.dump.age', 'db-20261211T030000Z.manifest.json'])
        self.assertEqual(verificar_arquivos(ler_manifesto(manifesto), pasta), [])


if __name__ == '__main__':
    unittest.main()
