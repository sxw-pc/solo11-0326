"""Consumer authorization and durable delivery decisions."""

from . import builds, graph
from .store import choice, integer, one, result, strict_json, token


ISSUERS = {'fresh': 'catalog-steward', 'historical': 'archive-steward'}


def grant(db, at, channel, key, reader, grantor, purpose, max_age=0):
    for name in (channel, key, reader, grantor):
        token(name)
    choice(purpose, *ISSUERS)
    integer(max_age, 0, 1000)
    if grantor != ISSUERS[purpose] or (purpose == 'fresh' and max_age) or (purpose == 'historical' and not max_age):
        return result('grant_terms_denied', channel=channel)
    if not graph.recipe(db, key):
        return result('recipe_unknown', key=key)
    if one(db, 'SELECT channel FROM service_grants WHERE channel=?', (channel,)):
        return result('channel_in_use', channel=channel)
    db.execute('INSERT INTO service_grants VALUES(?,?,?,?,?,?)', (channel, key, reader, grantor, purpose, max_age))
    return result('service_granted', channel=channel, key=key, purpose=purpose)


def choose(db, grant, at):
    key = grant['key']
    current = builds.head(db, key)
    if current is None:
        return 'no_publication', None
    blocked = graph.is_revoked(db, strict_json(current['inputs']))
    if blocked:
        return 'input_revoked', None
    if not builds.dirty(db, key):
        return 'current_generation', current
    if grant['purpose'] == 'historical' and at < current['published_at'] + grant['max_age']:
        return 'historical_generation', current
    return 'waiting_for_refresh', None


def fetch(db, at, channel, reader, receipt):
    for name in (channel, reader, receipt):
        token(name)
    authority = one(db, 'SELECT * FROM service_grants WHERE channel=?', (channel,))
    if not authority or authority['reader'] != reader:
        return result('reader_authority_required', channel=channel)
    prior = one(db, 'SELECT * FROM service_receipts WHERE receipt=?', (receipt,))
    if prior:
        if prior['channel'] != channel:
            return result('receipt_scope_conflict', receipt=receipt)
        # A receipt is a historical decision, not a new authorization to serve its value.
        return result('receipt_preexists', receipt=receipt, decision=prior['decision'], version=prior['version'])
    decision, generation = choose(db, authority, at)
    version, value = (generation['version'], generation['value']) if generation else (None, None)
    db.execute('INSERT INTO service_receipts VALUES(?,?,?,?,?,?)', (receipt, channel, at, decision, version, value))
    return result(decision, channel=channel, receipt=receipt, version=version, value=value)
