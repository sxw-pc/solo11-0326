from dependencycache.app import STORE
from tests.scenario import CacheCase


class VerticalPaths(CacheCase):
    def test_transitive_source_change_fences_prepared_parent_then_recovers(self):
        self.setup_graph()
        self.prepared('kit', 'before-paper-change')
        changed = self.set_current('paper', 9, 1)
        self.assertEqual(changed['affected'], ['kit', 'sheet'])
        self.assertEqual(self.fetch('current_generation', 'shipping', 'shipping-r1')['value'], 2)
        self.assertEqual(self.cli(self.db, 'build', 'publish', '--id', 'reopened-publish',
                                  '--at', str(self.tick), '--data', '{"actor":"calculator","run":"before-paper-change"}')['status'],
                         'publication_fenced')
        self.assertIsNone(self.fetch('waiting_for_refresh', 'sale', 'catalog-wait')['value'])
        blocked = self.expect('dependencies_unavailable', 'build.prepare', key='kit', actor='calculator', run='too-early')
        self.assertEqual(blocked['missing'], ['sheet'])
        self.install('sheet', 'sheet-r2')
        self.install('kit', 'kit-r2')
        self.assertEqual(self.fetch('current_generation', 'sale', 'catalog-r2')['value'], 18)
        self.assert_replay()

    def test_historical_authority_diverges_then_revoked_ancestry_blocks_both(self):
        self.setup_graph()
        self.set_current('paper', 9, 1)
        self.assertIsNone(self.fetch('waiting_for_refresh', 'sale', 'sale-wait')['value'])
        original_read = self.command('serve.fetch', channel='archive', reader='archive', receipt='exhibit-original')
        old = STORE.execute(self.db, original_read)
        self.assertEqual(old['status'], 'historical_generation')
        self.assertEqual((old['value'], old['version']), (14, 1))
        revoked = self.expect('source_revoked', 'graph.revoke', key='paper', actor='meter', version=1)
        self.assertEqual(revoked['affected'], [])
        self.assertIsNone(self.fetch('input_revoked', 'archive', 'exhibit-revoked')['value'])
        self.assertIsNone(self.fetch('input_revoked', 'sale', 'sale-revoked')['value'])
        old_receipt = self.fetch('receipt_preexists', 'archive', 'exhibit-original')
        self.assertNotIn('value', old_receipt)
        retried = STORE.execute(self.db, original_read)
        self.assertTrue(retried['duplicate'])
        self.assertNotIn('value', retried)
        self.install('sheet', 'sheet-r2')
        self.install('kit', 'kit-r2')
        self.assertEqual(self.fetch('current_generation', 'archive', 'exhibit-new')['value'], 18)
        self.assert_replay()

    def test_failed_publish_rolls_back_and_exact_winner_receipt_survives_retry(self):
        self.setup_graph()
        self.define('kit', ['sheet', 'packing'], predecessor=1, reducer='max')
        self.prepared('kit', 'candidate-a')
        self.prepared('kit', 'candidate-b')
        command = self.command('build.publish', actor='calculator', run='candidate-a')
        with self.assertRaisesRegex(RuntimeError, 'simulated storage interruption'):
            with STORE.connect(self.db) as db, STORE.transaction(db, write=True):
                STORE.apply(db, command)
                raise RuntimeError('simulated storage interruption')
        self.assertEqual([row['version'] for row in self.table('materializations') if row['key'] == 'kit'], [1])
        published = STORE.execute(self.db, command)
        self.assertEqual((published['version'], published['value']), (2, 12))
        self.assertTrue(STORE.execute(self.db, command)['duplicate'])
        self.expect('publication_fenced', 'build.publish', actor='calculator', run='candidate-b')
        recovered = self.expect('publication_recovered', 'build.publish', actor='calculator', run='candidate-a')
        self.assertEqual((recovered['version'], recovered['value']), (2, 12))
        self.assertEqual(self.fetch('current_generation', 'sale', 'sale-r2')['value'], 12)
        self.assert_replay()
