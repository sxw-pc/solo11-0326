"""Build recipes from exact dependency proofs and publish with a head check."""

from . import graph
from .store import encode, one, result, strict_json, token


def head(db, key):
    return one(db, 'SELECT * FROM materializations WHERE key=? ORDER BY version DESC LIMIT 1', (key,))


def dirty(db, key):
    return one(db, 'SELECT * FROM dirty_keys WHERE key=?', (key,))


def proof(db, key):
    if graph.recipe(db, key):
        row = head(db, key)
        if not row or dirty(db, key):
            return None
        ancestry = strict_json(row['inputs'])
        if graph.is_revoked(db, ancestry):
            return None
        return ['cache', key, row['version']], row['value'], ancestry
    row = graph.source(db, key)
    if row is None or row['value'] is None:
        return None
    ancestry = [[key, row['version']]]
    if graph.is_revoked(db, ancestry):
        return None
    return ['source', key, row['version']], row['value'], ancestry


def collect(db, key, version):
    missing, proofs, values, leaves = [], [], [], set()
    for dependency in graph.dependencies(db, key, version):
        current = proof(db, dependency)
        if current is None:
            missing.append(dependency)
        else:
            identity, value, ancestry = current
            proofs.append(identity)
            values.append(value)
            leaves.update(map(tuple, ancestry))
    return missing, proofs, values, sorted(map(list, leaves))


def prepare(db, at, key, actor, run):
    for value in (key, actor, run):
        token(value)
    recipe = graph.recipe(db, key)
    if not recipe or recipe['owner'] != actor:
        return result('recipe_authority_required', key=key)
    existing = one(db, 'SELECT key,state FROM computation_runs WHERE run=?', (run,))
    if existing:
        return result('run_exists', run=run, **existing)
    missing, proofs, values, leaves = collect(db, key, recipe['version'])
    if missing:
        return result('dependencies_unavailable', key=key, missing=missing)
    value = sum(values) if recipe['reducer'] == 'sum' else max(values)
    if abs(value) > 10**15:
        return result('aggregate_out_of_bounds', key=key)
    previous = head(db, key)
    base = previous['version'] if previous else 0
    db.execute('INSERT INTO computation_runs VALUES(?,?,?,?,?,?,?,?,?)',
               (run, key, recipe['version'], value, encode(proofs), encode(leaves), base, at, 'prepared'))
    return result('run_prepared', run=run, recipe=recipe['version'], predecessor=base,
                  dependencies=proofs, value=value)


def publish(db, at, run, actor):
    token(run)
    token(actor)
    plan = one(db, 'SELECT * FROM computation_runs WHERE run=?', (run,))
    if not plan:
        return result('run_unknown', run=run)
    key = plan['key']
    recipe = graph.recipe(db, key)
    if recipe['owner'] != actor:
        return result('recipe_authority_required', key=key)
    if plan['state'] == 'published':
        issued = one(db, 'SELECT version,value FROM materializations WHERE run=?', (run,))
        return result('publication_recovered', run=run, **issued)
    if plan['state'] == 'superseded':
        return result('run_already_superseded', run=run)
    previous = head(db, key)
    base = previous['version'] if previous else 0
    missing, proofs, _, leaves = collect(db, key, recipe['version'])
    if base != plan['predecessor'] or missing or recipe['version'] != plan['recipe'] or (
            encode(proofs) != plan['dependency_proofs'] or encode(leaves) != plan['inputs']):
        db.execute("UPDATE computation_runs SET state='superseded' WHERE run=?", (run,))
        return result('publication_fenced', run=run, current=base, missing=missing)
    db.execute('INSERT INTO materializations VALUES(?,?,?,?,?,?,?)',
               (key, base + 1, plan['recipe'], run, at, plan['value'], plan['inputs']))
    db.execute("UPDATE computation_runs SET state='published' WHERE run=?", (run,))
    graph.mark_affected(db, key, at, f'{key}:publication:{base + 1}')
    db.execute('DELETE FROM dirty_keys WHERE key=?', (key,))
    return result('generation_published', key=key, run=run, version=base + 1, value=plan['value'])
