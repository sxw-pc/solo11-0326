from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dependencycache.app import STORE
from dependencycache.replay import audit
from tests.scenario import CacheCase


class Rules(CacheCase):
    def test_cycle_and_owner_conflict_leave_current_recipe_intact(self):
        self.setup_graph()
        self.expect('dependency_cycle', 'graph.define', key='sheet', actor='calculator', predecessor=1,
                    reducer='sum', inputs=['kit'])
        self.expect('recipe_authority_required', 'graph.define', key='sheet', actor='meter', predecessor=1,
                    reducer='max', inputs=['ink'])
        self.expect('recipe_predecessor_changed', 'graph.define', key='sheet', actor='calculator', predecessor=0,
                    reducer='max', inputs=['ink'])
        self.assertEqual(self.fetch('current_generation', 'sale', 'ok')['value'], 14)
        self.assertEqual(len(self.table('recipes')), 3)

    def test_recipe_edge_change_rebuilds_from_new_inputs_only(self):
        self.setup_graph()
        self.define('sheet', ['ink'], predecessor=1)
        self.install('sheet', 'sheet-r2')
        self.assertEqual(self.install('kit', 'kit-r2')['value'], 9)
        self.assertEqual(self.set_current('paper', 100, 1)['affected'], [])
        self.assertEqual(self.fetch('current_generation', 'sale', 'unchanged')['value'], 9)
        self.assert_replay()

    def test_tombstone_and_wrong_predecessor_cannot_make_a_false_fresh_head(self):
        self.setup_graph()
        self.expect('source_withdrawn', 'graph.revise', key='ink', actor='meter', predecessor=1, value=None)
        self.expect('source_predecessor_changed', 'graph.revise', key='ink', actor='meter', predecessor=1, value=2)
        outcome = self.expect('dependencies_unavailable', 'build.prepare', key='sheet', actor='calculator', run='blocked')
        self.assertEqual(outcome['missing'], ['ink'])
        self.set_current('ink', 2, 2)
        self.install('sheet', 'sheet-r3')
        self.assertEqual(self.install('kit', 'kit-r3')['value'], 9)

    def test_historical_age_is_exclusive_and_child_refresh_is_required(self):
        self.setup_graph()
        published_at = next(row['published_at'] for row in self.table('materializations') if row['key'] == 'kit')
        self.set_current('paper', 9, 1)
        self.fetch('historical_generation', 'archive', 'age-ok', at=published_at+99)
        self.fetch('waiting_for_refresh', 'archive', 'age-block', at=published_at+100)
        self.install('sheet', 'sheet-refresh')
        self.fetch('waiting_for_refresh', 'sale', 'downstream-dirty')
        self.install('kit', 'kit-refresh')
        self.fetch('current_generation', 'sale', 'open')

    def test_grants_and_receipts_cannot_cross_channels(self):
        self.setup_graph()
        self.expect('grant_terms_denied', 'serve.grant', key='kit', channel='rogue', reader='rogue',
                    grantor='catalog-steward', purpose='historical', max_age=20)
        self.expect('reader_authority_required', 'serve.fetch', channel='sale', reader='archive', receipt='a')
        self.fetch('current_generation', 'sale', 'one')
        self.fetch('receipt_scope_conflict', 'archive', 'one')

    def test_two_writers_cannot_publish_the_same_predecessor(self):
        self.setup_graph()
        self.prepared('kit', 'first')
        self.prepared('kit', 'second')
        same_tick = self.tick + 1
        jobs = [self.command('build.publish', at=same_tick, run=run, actor='calculator')
                for run in ('first', 'second')]
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda cmd: STORE.execute(self.db, cmd), jobs))
        self.assertEqual(sorted(x['status'] for x in results), ['generation_published', 'publication_fenced'])
        self.assert_replay()

    def test_replay_detects_deleted_rows_edited_results_and_truncated_tail(self):
        self.setup_graph()
        self.fetch('current_generation', 'sale', 'preserved')
        self.expect('reader_authority_required', 'serve.fetch', channel='sale', reader='other', receipt='tail')
        changes = [
            ('lost.sqlite', "DELETE FROM service_receipts WHERE receipt='preserved'", 'business_state'),
            ('result.sqlite', "UPDATE command_journal SET outcome='{}' WHERE seq=1", 'decision'),
            ('tail.sqlite', 'DELETE FROM command_journal WHERE seq=(SELECT MAX(seq) FROM command_journal)', 'journal_head'),
            ('raw.sqlite', "UPDATE command_journal SET command=replace(command,'meter','fake') WHERE seq=1", 'input_or_chain'),
        ]
        for name, sql, expected in changes:
            with self.subTest(name=name):
                report = audit(STORE, self.corrupt(name, sql))
                self.assertFalse(report['verified'])
                self.assertIn(expected, [row['kind'] for row in report['differences']])
        self.assert_replay()

    def test_cli_scenarios_grade_each_subsystem_and_rebuild_originals(self):
        fixtures = Path(__file__).resolve().parents[1] / 'fixtures'
        for name, good, bad in [('graph', 'recipe_defined', 'dependency_cycle'),
                                ('build', 'generation_published', 'publication_fenced'),
                                ('serve', 'historical_generation', 'waiting_for_refresh')]:
            db = self.root / f'{name}.sqlite'
            demo = self.cli(db, 'demo', '--inputs', str(fixtures / f'{name}.json'))
            statuses = {row['status'] for row in demo['decisions']}
            self.assertTrue({good, bad}.issubset(statuses))
            self.assertTrue(self.cli(db, 'audit')['verified'])
