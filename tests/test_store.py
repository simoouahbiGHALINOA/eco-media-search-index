import contextlib
import io
import unittest
from pathlib import Path

from eco_media_search_index import EcoMediaSearchIndexStore
from eco_media_search_index.__main__ import main


class MediaSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.database = Path(__file__).with_name("test_media.sqlite3")
        self.database.unlink(missing_ok=True)
        self.store = EcoMediaSearchIndexStore(self.database)

    def tearDown(self) -> None:
        self.database.unlink(missing_ok=True)

    def test_title_hits_rank_above_keyword_hits(self) -> None:
        self.store.add_asset("poster", "Ocean campaign poster", "image")
        self.store.add_asset("audio", "Summer soundtrack", "audio", tags=["ocean"])

        results = self.store.search("ocean")

        self.assertEqual(["poster", "audio"], [result["entity_id"] for result in results])
        self.assertGreater(results[0]["score"], results[1]["score"])

    def test_search_covers_assets_releases_and_catalogs(self) -> None:
        self.store.add_asset("asset-1", "Launch studio footage", "video")
        self.store.add_release(
            "release-1", "asset-1", "Premiere launch", "v2", status="published"
        )
        self.store.add_catalog("catalog-1", "Launch collection")

        self.assertEqual(
            {"asset", "release", "catalog"},
            {result["entity_type"] for result in self.store.search("launch")},
        )

    def test_updates_replace_old_index_terms(self) -> None:
        self.store.add_asset("asset-1", "Old framing", "image")
        self.store.add_asset("asset-1", "New framing", "image")

        self.assertEqual([], self.store.search("old"))
        self.assertEqual("asset-1", self.store.search("new")[0]["entity_id"])

    def test_catalog_membership_and_foreign_key_validation(self) -> None:
        with self.assertRaises(ValueError):
            self.store.add_release("release-1", "missing", "Release", "1")
        with self.assertRaises(ValueError):
            self.store.add_to_catalog("missing", "missing")

        self.store.add_asset("asset-1", "Landscape", "image")
        self.store.add_catalog("catalog-1", "Nature")
        self.assertEqual(
            {"catalog_id": "catalog-1", "asset_id": "asset-1", "position": 2},
            self.store.add_to_catalog("catalog-1", "asset-1", position=2),
        )

    def test_input_validation(self) -> None:
        with self.assertRaises(ValueError):
            self.store.add_asset("asset-1", "Title", "executable")
        with self.assertRaises(ValueError):
            self.store.add_asset("asset-1", "Title", "image", tags="not-a-list")
        with self.assertRaises(ValueError):
            self.store.add_asset("asset-1", "Title", "image", created_at="tomorrow")
        with self.assertRaises(ValueError):
            self.store.search("   ")
        with self.assertRaises(ValueError):
            self.store.search("title", limit=0)
        with self.assertRaises(ValueError):
            self.store.add_to_catalog("catalog", "asset", position=True)

    def test_cli_writes_and_searches_persistent_database(self) -> None:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(
                [
                    "--db",
                    str(self.database),
                    "add-asset",
                    "--id",
                    "asset-cli",
                    "--title",
                    "CLI landscape",
                    "--type",
                    "image",
                ]
            )
        self.assertEqual(0, status)
        self.assertIn("asset-cli", output.getvalue())

        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = main(["--db", str(self.database), "search", "landscape"])
        self.assertEqual(0, status)
        self.assertIn("asset-cli", output.getvalue())


if __name__ == "__main__":
    unittest.main()
