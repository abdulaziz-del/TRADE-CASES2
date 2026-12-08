PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS agreements (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    title_ar TEXT,
    status TEXT NOT NULL,
    verification TEXT NOT NULL,
    metadata TEXT NOT NULL CHECK (json_valid(metadata))
);
CREATE TABLE IF NOT EXISTS agreement_types (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    type TEXT NOT NULL,
    PRIMARY KEY (agreement_id,type)
);
CREATE TABLE IF NOT EXISTS agreement_parties (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    member_id TEXT NOT NULL,
    role TEXT NOT NULL,
    source_name TEXT NOT NULL,
    PRIMARY KEY (agreement_id,member_id,role)
);
CREATE TABLE IF NOT EXISTS agreement_versions (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    version TEXT NOT NULL,
    retrieved TEXT NOT NULL,
    snapshot TEXT NOT NULL CHECK (json_valid(snapshot)),
    PRIMARY KEY (agreement_id,version)
);
CREATE TABLE IF NOT EXISTS agreement_documents (
    id TEXT PRIMARY KEY,
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    language TEXT NOT NULL,
    kind TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS legal_provisions (
    id TEXT PRIMARY KEY,
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    document_id TEXT NOT NULL REFERENCES agreement_documents(id),
    part TEXT,
    article TEXT NOT NULL,
    paragraph TEXT,
    text TEXT NOT NULL,
    anchor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agreement_dispute_links (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    dispute_id TEXT NOT NULL,
    relationship TEXT NOT NULL,
    PRIMARY KEY (agreement_id,dispute_id,relationship)
);
CREATE TABLE IF NOT EXISTS field_provenance (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    field TEXT NOT NULL,
    source_url TEXT NOT NULL,
    verified_on TEXT NOT NULL,
    PRIMARY KEY (agreement_id,field)
);
CREATE TABLE IF NOT EXISTS synchronization_logs (
    id INTEGER PRIMARY KEY,
    checked_on TEXT NOT NULL,
    report TEXT NOT NULL CHECK (json_valid(report))
);

CREATE TABLE IF NOT EXISTS agreement_signatories (
    agreement_id TEXT NOT NULL REFERENCES agreements(id),
    member_id TEXT NOT NULL,
    role TEXT NOT NULL,
    source_name TEXT NOT NULL,
    PRIMARY KEY (agreement_id,member_id,role)
);
