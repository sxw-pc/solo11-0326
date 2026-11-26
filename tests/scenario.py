from tests.support import WorkbenchTest


class CacheCase(WorkbenchTest):
    def set_current(self, key, value, predecessor=0):
        return self.expect('source_revised', 'graph.revise', key=key, actor='meter',
                           predecessor=predecessor, value=value)

    def define(self, key, inputs, predecessor=0, reducer='sum'):
        return self.expect('recipe_defined', 'graph.define', key=key, actor='calculator',
                           predecessor=predecessor, reducer=reducer, inputs=inputs)

    def prepared(self, key, run):
        return self.expect('run_prepared', 'build.prepare', key=key, actor='calculator', run=run)

    def install(self, key, run):
        self.prepared(key, run)
        return self.expect('generation_published', 'build.publish', actor='calculator', run=run)

    def grant(self, channel, key, *, archive=False, age=100):
        issuer = 'archive-steward' if archive else 'catalog-steward'
        self.expect('service_granted', 'serve.grant', key=key, channel=channel, reader=channel,
                    grantor=issuer, purpose='historical' if archive else 'fresh', max_age=age if archive else 0)

    def fetch(self, status, channel, receipt, *, at=None):
        return self.expect(status, 'serve.fetch', channel=channel, reader=channel, receipt=receipt, at=at)

    def setup_graph(self):
        for key, value in (('paper', 5), ('ink', 7), ('packing', 2)):
            self.expect('source_registered', 'graph.register', key=key, owner='meter')
            self.set_current(key, value)
        self.define('sheet', ['paper', 'ink'])
        self.define('kit', ['packing', 'sheet'])
        self.define('crate', ['packing'])
        self.install('sheet', 'sheet-r1')
        self.install('kit', 'kit-r1')
        self.install('crate', 'crate-r1')
        self.grant('sale', 'kit')
        self.grant('archive', 'kit', archive=True)
        self.grant('shipping', 'crate')
