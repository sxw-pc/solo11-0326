"""Wire the three domain entry groups to durable command intake."""

from pathlib import Path

from . import builds, graph, serving
from .store import Store


STORE = Store(Path(__file__).with_name('schema.sql').read_text(encoding='utf-8-sig'), {
    'graph.register': graph.register,
    'graph.revise': graph.revise,
    'graph.revoke': graph.revoke,
    'graph.define': graph.define,
    'build.prepare': builds.prepare,
    'build.publish': builds.publish,
    'serve.grant': serving.grant,
    'serve.fetch': serving.fetch,
})
