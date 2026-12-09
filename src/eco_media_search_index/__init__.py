"""SQLite-backed search for production assets, releases, and catalogs."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Generator, Iterable

__all__ = ["EcoMediaSearchIndexStore"]

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_MEDIA_TYPES = {"audio", "document", "image", "other", "video"}
_RELEASE_STATUSES = {"archived", "draft", "published", "scheduled"}
_WEIGHTS = {"title": 10, "description": 3, "keywords": 5}


def _text(value: object, field: str, *, maximum: int = 5000) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    result = value.strip()
    if not result:
        raise ValueError(f"{field} must not be empty")
    if len(result) > maximum:
        raise ValueError(f"{field} must be at most {maximum} characters")
    return result


def _optional_text(value: object, field: str, *, maximum: int = 5000) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{field} must be text")
    result = value.strip()
    if len(result) > maximum:
        raise ValueError(f"{field} must be at most {maximum} characters")
    return result


def _timestamp(value: str | None, field: str) -> str:
    if value is None:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    result = _text(value, field, maximum=40)
    try:
        datetime.fromisoformat(result.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO 8601 date or timestamp") from exc
    return result


def _terms(value: str) -> Counter[str]:
    return Counter(token.casefold() for token in _TOKEN.findall(value))


class EcoMediaSearchIndexStore:
    """Persist validated media records and rank their matching search terms."""

    def __init__(self, database: str | Path) -> None:
        self.database = str(database)
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    asset_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    description TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS releases (
                    release_id TEXT PRIMARY KEY,
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    released_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalogs (
                    catalog_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS catalog_assets (
                    catalog_id TEXT NOT NULL REFERENCES catalogs(catalog_id) ON DELETE CASCADE,
                    asset_id TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE CASCADE,
                    position INTEGER NOT NULL DEFAULT 0 CHECK(position >= 0),
                    PRIMARY KEY (catalog_id, asset_id)
                );
                CREATE TABLE IF NOT EXISTS search_documents (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    PRIMARY KEY (entity_type, entity_id)
                );
                CREATE TABLE IF NOT EXISTS search_terms (
                    entity_type TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    term TEXT NOT NULL,
                    title_frequency INTEGER NOT NULL,
                    description_frequency INTEGER NOT NULL,
                    keyword_frequency INTEGER NOT NULL,
                    PRIMARY KEY (entity_type, entity_id, term),
                    FOREIGN KEY (entity_type, entity_id)
                        REFERENCES search_documents(entity_type, entity_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS search_terms_term_idx ON search_terms(term);
                """
            )

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _index(
        connection: sqlite3.Connection,
        entity_type: str,
        entity_id: str,
        title: str,
        description: str,
        keywords: str,
    ) -> None:
        connection.execute(
            """INSERT INTO search_documents(entity_type, entity_id, title, description)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(entity_type, entity_id) DO UPDATE SET
                   title = excluded.title, description = excluded.description""",
            (entity_type, entity_id, title, description),
        )
        connection.execute(
            "DELETE FROM search_terms WHERE entity_type = ? AND entity_id = ?",
            (entity_type, entity_id),
        )
        title_terms = _terms(title)
        description_terms = _terms(description)
        keyword_terms = _terms(keywords)
        for term in title_terms.keys() | description_terms.keys() | keyword_terms.keys():
            connection.execute(
                """INSERT INTO search_terms
                   (entity_type, entity_id, term, title_frequency,
                    description_frequency, keyword_frequency)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    entity_type,
                    entity_id,
                    term,
                    title_terms[term],
                    description_terms[term],
                    keyword_terms[term],
                ),
            )

    def add_asset(
        self,
        asset_id: str,
        title: str,
        media_type: str,
        *,
        description: str = "",
        tags: Iterable[str] = (),
        created_at: str | None = None,
    ) -> dict[str, object]:
        identifier = _text(asset_id, "asset_id", maximum=128)
        clean_title = _text(title, "title", maximum=200)
        clean_type = _text(media_type, "media_type", maximum=20).casefold()
        if clean_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type must be one of {', '.join(sorted(_MEDIA_TYPES))}")
        clean_description = _optional_text(description, "description")
        if isinstance(tags, (str, bytes)):
            raise ValueError("tags must be an iterable of text values")
        try:
            clean_tags = sorted({_text(tag, "tag", maximum=80) for tag in tags})
        except TypeError as exc:
            raise ValueError("tags must be an iterable of text values") from exc
        timestamp = _timestamp(created_at, "created_at")
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO assets(asset_id, title, media_type, description, tags, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(asset_id) DO UPDATE SET title = excluded.title,
                       media_type = excluded.media_type, description = excluded.description,
                       tags = excluded.tags, created_at = excluded.created_at""",
                (
                    identifier,
                    clean_title,
                    clean_type,
                    clean_description,
                    json.dumps(clean_tags, ensure_ascii=False),
                    timestamp,
                ),
            )
            self._index(
                connection,
                "asset",
                identifier,
                clean_title,
                clean_description,
                " ".join((clean_type, *clean_tags)),
            )
        return {
            "asset_id": identifier,
            "title": clean_title,
            "media_type": clean_type,
            "description": clean_description,
            "tags": clean_tags,
            "created_at": timestamp,
        }

    def add_release(
        self,
        release_id: str,
        asset_id: str,
        title: str,
        version: str,
        *,
        status: str = "draft",
        notes: str = "",
        released_at: str | None = None,
    ) -> dict[str, object]:
        identifier = _text(release_id, "release_id", maximum=128)
        asset = _text(asset_id, "asset_id", maximum=128)
        clean_title = _text(title, "title", maximum=200)
        clean_version = _text(version, "version", maximum=40)
        clean_status = _text(status, "status", maximum=20).casefold()
        if clean_status not in _RELEASE_STATUSES:
            raise ValueError(f"status must be one of {', '.join(sorted(_RELEASE_STATUSES))}")
        clean_notes = _optional_text(notes, "notes")
        timestamp = _timestamp(released_at, "released_at")
        with self._connect() as connection:
            if connection.execute(
                "SELECT 1 FROM assets WHERE asset_id = ?", (asset,)
            ).fetchone() is None:
                raise ValueError(f"asset_id does not exist: {asset}")
            connection.execute(
                """INSERT INTO releases
                   (release_id, asset_id, title, version, status, notes, released_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(release_id) DO UPDATE SET asset_id = excluded.asset_id,
                       title = excluded.title, version = excluded.version, status = excluded.status,
                       notes = excluded.notes, released_at = excluded.released_at""",
                (
                    identifier,
                    asset,
                    clean_title,
                    clean_version,
                    clean_status,
                    clean_notes,
                    timestamp,
                ),
            )
            self._index(
                connection,
                "release",
                identifier,
                clean_title,
                clean_notes,
                f"{clean_version} {clean_status} {asset}",
            )
        return {
            "release_id": identifier,
            "asset_id": asset,
            "title": clean_title,
            "version": clean_version,
            "status": clean_status,
            "notes": clean_notes,
            "released_at": timestamp,
        }

    def add_catalog(
        self, catalog_id: str, title: str, *, description: str = ""
    ) -> dict[str, object]:
        identifier = _text(catalog_id, "catalog_id", maximum=128)
        clean_title = _text(title, "title", maximum=200)
        clean_description = _optional_text(description, "description")
        with self._connect() as connection:
            connection.execute(
                """INSERT INTO catalogs(catalog_id, title, description) VALUES (?, ?, ?)
                   ON CONFLICT(catalog_id) DO UPDATE SET title = excluded.title,
                       description = excluded.description""",
                (identifier, clean_title, clean_description),
            )
            self._index(
                connection, "catalog", identifier, clean_title, clean_description, ""
            )
        return {
            "catalog_id": identifier,
            "title": clean_title,
            "description": clean_description,
        }

    def add_to_catalog(
        self, catalog_id: str, asset_id: str, *, position: int = 0
    ) -> dict[str, object]:
        catalog = _text(catalog_id, "catalog_id", maximum=128)
        asset = _text(asset_id, "asset_id", maximum=128)
        if type(position) is not int or position < 0:
            raise ValueError("position must be a non-negative integer")
        with self._connect() as connection:
            if connection.execute(
                "SELECT 1 FROM catalogs WHERE catalog_id = ?", (catalog,)
            ).fetchone() is None:
                raise ValueError(f"catalog_id does not exist: {catalog}")
            if connection.execute(
                "SELECT 1 FROM assets WHERE asset_id = ?", (asset,)
            ).fetchone() is None:
                raise ValueError(f"asset_id does not exist: {asset}")
            connection.execute(
                """INSERT INTO catalog_assets(catalog_id, asset_id, position)
                   VALUES (?, ?, ?)
                   ON CONFLICT(catalog_id, asset_id) DO UPDATE
                   SET position = excluded.position""",
                (catalog, asset, position),
            )
        return {"catalog_id": catalog, "asset_id": asset, "position": position}

    def search(self, query: str, *, limit: int = 20) -> list[dict[str, object]]:
        clean_query = _text(query, "query", maximum=200)
        terms = list(dict.fromkeys(token.casefold() for token in _TOKEN.findall(clean_query)))
        if not terms:
            raise ValueError("query must contain at least one searchable word")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("limit must be an integer between 1 and 100")
        placeholders = ",".join("?" for _ in terms)
        weights = _WEIGHTS
        sql = f"""
            SELECT d.entity_type, d.entity_id, d.title, d.description,
                   SUM(st.title_frequency * {weights['title']}
                       + st.description_frequency * {weights['description']}
                       + st.keyword_frequency * {weights['keywords']}) AS score,
                   COUNT(DISTINCT st.term) AS matched_terms
            FROM search_terms AS st
            JOIN search_documents AS d
              ON d.entity_type = st.entity_type AND d.entity_id = st.entity_id
            WHERE st.term IN ({placeholders})
            GROUP BY d.entity_type, d.entity_id
            ORDER BY score DESC, matched_terms DESC, d.entity_type, d.title, d.entity_id
            LIMIT ?
        """
        with self._connect() as connection:
            rows = connection.execute(sql, (*terms, limit)).fetchall()
        return [
            {
                "entity_type": row["entity_type"],
                "entity_id": row["entity_id"],
                "title": row["title"],
                "description": row["description"],
                "score": row["score"],
                "matched_terms": row["matched_terms"],
            }
            for row in rows
        ]
