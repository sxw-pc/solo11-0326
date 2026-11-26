CREATE TABLE IF NOT EXISTS source_owners (
    key TEXT PRIMARY KEY, owner TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS source_versions (
    key TEXT NOT NULL REFERENCES source_owners(key), version INTEGER NOT NULL,
    value INTEGER, accepted_at INTEGER NOT NULL, PRIMARY KEY(key,version)
);
CREATE TABLE IF NOT EXISTS revoked_inputs (
    key TEXT NOT NULL, version INTEGER NOT NULL, revoked_at INTEGER NOT NULL,
    PRIMARY KEY(key,version), FOREIGN KEY(key,version) REFERENCES source_versions(key,version)
);
CREATE TABLE IF NOT EXISTS recipes (
    key TEXT NOT NULL, version INTEGER NOT NULL, owner TEXT NOT NULL,
    reducer TEXT NOT NULL, PRIMARY KEY(key,version)
);
CREATE TABLE IF NOT EXISTS recipe_edges (
    key TEXT NOT NULL, version INTEGER NOT NULL, dependency TEXT NOT NULL,
    PRIMARY KEY(key,version,dependency), FOREIGN KEY(key,version) REFERENCES recipes(key,version)
);
CREATE TABLE IF NOT EXISTS dirty_keys (
    key TEXT PRIMARY KEY, at INTEGER NOT NULL, cause TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS computation_runs (
    run TEXT PRIMARY KEY, key TEXT NOT NULL, recipe INTEGER NOT NULL,
    value INTEGER NOT NULL, dependency_proofs TEXT NOT NULL, inputs TEXT NOT NULL,
    predecessor INTEGER NOT NULL, captured_at INTEGER NOT NULL, state TEXT NOT NULL,
    FOREIGN KEY(key,recipe) REFERENCES recipes(key,version)
);
CREATE TABLE IF NOT EXISTS materializations (
    key TEXT NOT NULL, version INTEGER NOT NULL, recipe INTEGER NOT NULL,
    run TEXT NOT NULL UNIQUE REFERENCES computation_runs(run), published_at INTEGER NOT NULL,
    value INTEGER NOT NULL, inputs TEXT NOT NULL, PRIMARY KEY(key,version),
    FOREIGN KEY(key,recipe) REFERENCES recipes(key,version)
);
CREATE TABLE IF NOT EXISTS service_grants (
    channel TEXT PRIMARY KEY, key TEXT NOT NULL, reader TEXT NOT NULL,
    grantor TEXT NOT NULL, purpose TEXT NOT NULL, max_age INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS service_receipts (
    receipt TEXT PRIMARY KEY, channel TEXT NOT NULL REFERENCES service_grants(channel),
    at INTEGER NOT NULL, decision TEXT NOT NULL, version INTEGER, value INTEGER
);
