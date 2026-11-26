"""Source revisions and the active cached dependency graph."""

from collections import defaultdict, deque

from .store import all_rows, choice, identifiers, integer, one, result, token


def active_recipes(db):
    return all_rows(db, '''SELECT r.* FROM recipes r WHERE r.version=(
        SELECT max(v.version) FROM recipes v WHERE v.key=r.key) ORDER BY key''')


def recipe(db, key):
    return one(db, 'SELECT * FROM recipes WHERE key=? ORDER BY version DESC LIMIT 1', (key,))


def source(db, key):
    return one(db, 'SELECT * FROM source_versions WHERE key=? ORDER BY version DESC LIMIT 1', (key,))


def dependencies(db, key, version):
    return [row['dependency'] for row in all_rows(db, '''SELECT dependency FROM recipe_edges
        WHERE key=? AND version=? ORDER BY dependency''', (key, version))]


def active_graph(db):
    return {row['key']: dependencies(db, row['key'], row['version']) for row in active_recipes(db)}


def mark_affected(db, key, at, cause):
    graph = active_graph(db)
    users = defaultdict(list)
    for calculation, inputs in graph.items():
        for dependency in inputs:
            users[dependency].append(calculation)
    pending = deque([key])
    caught = set()
    while pending:
        changed = pending.popleft()
        if changed in caught:
            continue
        caught.add(changed)
        pending.extend(users[changed])
    dirty = sorted(caught.intersection(graph))
    db.executemany('''INSERT INTO dirty_keys VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET
        at=excluded.at,cause=excluded.cause''', ((node, at, cause) for node in dirty))
    return dirty


def register(db, at, key, owner):
    token(key)
    token(owner)
    if recipe(db, key) or one(db, 'SELECT owner FROM source_owners WHERE key=?', (key,)):
        return result('identity_in_use', key=key)
    db.execute('INSERT INTO source_owners VALUES(?,?)', (key, owner))
    return result('source_registered', key=key, owner=owner)


def revise(db, at, key, actor, predecessor, value):
    token(key)
    token(actor)
    integer(predecessor)
    if value is not None:
        integer(value, -10**9, 10**9)
    owner = one(db, 'SELECT owner FROM source_owners WHERE key=?', (key,))
    if not owner or owner['owner'] != actor:
        return result('source_authority_required', key=key)
    old = source(db, key)
    head = old['version'] if old else 0
    if head != predecessor:
        return result('source_predecessor_changed', key=key, current=head)
    version = head + 1
    db.execute('INSERT INTO source_versions VALUES(?,?,?,?)', (key, version, value, at))
    affected = mark_affected(db, key, at, f'{key}:revision:{version}')
    return result('source_withdrawn' if value is None else 'source_revised', key=key,
                  version=version, affected=affected)


def revoke(db, at, key, actor, version):
    token(key)
    token(actor)
    integer(version, 1)
    owner = one(db, 'SELECT owner FROM source_owners WHERE key=?', (key,))
    if not owner or owner['owner'] != actor:
        return result('source_authority_required', key=key)
    if not one(db, 'SELECT version FROM source_versions WHERE key=? AND version=?', (key, version)):
        return result('unknown_source_version', key=key, version=version)
    inserted = db.execute('INSERT OR IGNORE INTO revoked_inputs VALUES(?,?,?)', (key, version, at))
    if inserted.rowcount == 0:
        return result('already_revoked', key=key, version=version)
    head = source(db, key)
    affected = mark_affected(db, key, at, f'{key}:revoked:{version}') if head['version'] == version else []
    return result('source_revoked', key=key, version=version, affected=affected)


def is_revoked(db, inputs):
    return sorted([key, version] for key, version in inputs if one(
        db, 'SELECT version FROM revoked_inputs WHERE key=? AND version=?', (key, version)))


def reaches(graph, start, target):
    pending = list(start)
    visited = set()
    while pending:
        key = pending.pop()
        if key == target:
            return True
        if key not in visited:
            visited.add(key)
            pending.extend(graph.get(key, ()))
    return False


def define(db, at, key, actor, predecessor, reducer, inputs):
    token(key)
    token(actor)
    integer(predecessor)
    choice(reducer, 'sum', 'max')
    inputs = identifiers(inputs)
    if len(inputs) > 64:
        return result('recipe_too_wide', key=key)
    if one(db, 'SELECT owner FROM source_owners WHERE key=?', (key,)):
        return result('identity_in_use', key=key)
    old = recipe(db, key)
    head = old['version'] if old else 0
    if old and old['owner'] != actor:
        return result('recipe_authority_required', key=key)
    if head != predecessor:
        return result('recipe_predecessor_changed', key=key, current=head)
    graph = active_graph(db)
    if reaches(graph, inputs, key):
        return result('dependency_cycle', key=key)
    unknown = [dep for dep in inputs if dep not in graph and not one(
        db, 'SELECT key FROM source_owners WHERE key=?', (dep,))]
    if unknown:
        return result('unknown_dependencies', key=key, dependencies=unknown)
    version = head + 1
    db.execute('INSERT INTO recipes VALUES(?,?,?,?)', (key, version, actor, reducer))
    db.executemany('INSERT INTO recipe_edges VALUES(?,?,?)', ((key, version, dep) for dep in inputs))
    return result('recipe_defined', key=key, version=version,
                  affected=mark_affected(db, key, at, f'{key}:recipe:{version}'))
