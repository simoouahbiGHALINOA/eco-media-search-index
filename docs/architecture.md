# Architecture: Media Search Index

## Domain model

SQLite stores assets (`assets`), versioned publication releases (`releases`), named catalogs (`catalogs`), and catalog membership (`catalog_assets`). Foreign keys enforce release-to-asset and catalog-to-asset relationships; duplicate membership is prevented by a composite primary key. IDs are stable caller-supplied keys, and insert operations update existing records by ID.

## Search index

Every searchable entity has one row in `search_documents`. `search_terms` stores one posting per entity/token, including the token frequencies in title, description, and metadata. Updating a domain record replaces its search document and postings in the same SQLite transaction, so removed words do not remain searchable.

Queries are Unicode-tokenized and case-insensitive. SQLite selects documents whose postings match any query token and calculates the weighted score:

`title frequency × 10 + description frequency × 3 + metadata frequency × 5`

Results are ordered by score, number of matching terms, then stable entity fields. All data values are bound SQL parameters; only placeholder counts and fixed weights are interpolated into the query. A query must contain at least one word, and limits are restricted to 1–100.

## Validation and operations

The API rejects blank or oversized identifiers and text fields, unsupported media types and release states, non-text tags, malformed ISO 8601 timestamps, negative catalog positions, and references to unknown assets/catalogs. SQLite foreign keys remain enabled for every connection as a second integrity boundary. Connections are short-lived and use the standard-library `sqlite3` module; the database path is supplied by the caller.

The command line exposes asset, release, catalog, membership, and search operations. Run tests, Ruff, `compileall`, and a wheel build as shown in the repository README. The Pages site is a static documentation overview generated from `docs/` and does not expose the local database.
