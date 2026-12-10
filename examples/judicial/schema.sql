-- SQLite port of the judicial example's schema (no embeddings/pgvector).
CREATE TABLE processos (
  cnj TEXT PRIMARY KEY, court TEXT, decided DATE, theme TEXT
);
CREATE TABLE trechos (
  cnj TEXT REFERENCES processos (cnj), chunk INTEGER, body TEXT,
  PRIMARY KEY (cnj, chunk)
);
