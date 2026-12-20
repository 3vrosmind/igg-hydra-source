import copy
import unittest
from unittest.mock import patch
from lxml import html

import catalog as c

URI = "magnet:?xt=urn:btih:" + "a" * 40 + "&dn=Example.rar"
ROW = {"title": "Example (v1.2)", "uploadDate": "2025-01-01T00:00:00.000Z",
       "fileSize": "1.23 GB", "uris": [URI]}
URL = c.HOME + "example.html"


def index(page=1):
    return html.fromstring(f"""<html><article>
    <meta property="dateModified" content="new">
    <h2><a href="{c.HOME}{page}.html">Example</a></h2></article>
    <a class="page-numbers" href="{c.HOME}page/123">123</a></html>""")


class Fake:
    def get(self, url, ref=None):
        return index(1 if url == c.HOME else int(url.split("/")[-1]))


class CatalogTests(unittest.TestCase):
    def test_paging(self):
        self.assertEqual(c.listing(index()), ({c.HOME + "1.html": "new"}, 123))
        with self.assertRaises(ValueError):
            c.listing(html.fromstring("<p>Challenge</p>"))

    def test_redirects(self):
        self.assertIsNone(c.NoRedirect().redirect_request(None, None))
        with self.assertRaises(ValueError):
            c.Client().get("https://igg-games.com.evil.invalid/a")

    def test_magnet(self):
        self.assertEqual(c.read_magnet(URI + "&ws=http://example.test"), URI)
        for bad in ["https://example.test", URI[:33], URI.replace("aaaa", "ZZZZ")]:
            with self.assertRaises(ValueError):
                c.read_magnet(bad)

    def test_metadata(self):
        self.assertEqual(c.stamp("2025-01-01T02:00:00+02:00"), ROW["uploadDate"])
        self.assertEqual(c.version("Game (Build 1557 & DLC)"), "Build 1557")
        self.assertEqual(c.version("Game (v1.22b)"), "v1.22b")
        self.assertIsNone(c.version("Game 2"))

    @patch("catalog.time.sleep")
    def test_button(self, sleep):
        token = "AB" * 30
        page = html.fromstring(f"""<html><h2 id="countdown">5</h2>
        <script>function generateDownloadUrl(){{let token='{token}'; '/get-url.php?url='}}</script></html>""")
        with patch.object(c.Client, "get", side_effect=[page, html.fromstring(f"<html><input value='{URI}'></html>")]) as get:
            self.assertEqual(c.resolve(c.Client(), c.BRIDGE + "url-generator.php?url=test", URL), URI)
            self.assertEqual(get.call_args.args[0], c.BRIDGE + "get-url.php?url=" + "B"*13 + "A"*13)
            sleep.assert_called_once_with(5.25)

    def test_scrape(self):
        detail = html.fromstring(f"""<html><article><h1>Example Free Download (v1.2)</h1>
          <meta property='datePublished' content='2025-01-01T00:00:00Z'>
          <p><span>Release Date: </span>22 Oct, 2024</p>
          <p><a href='{c.TORRENT}example.html'>Torrent</a></p></article></html>""")
        release = html.fromstring(f"""<html><article><h1>Example (v1.2)</h1>
          <p><span>Storage: </span>50 GB</p><p><span>Release Size: </span>1,23 GB</p>
          <p><a href='{URI}'>Link</a></p></article></html>""")
        with patch.object(c.Client, "get", side_effect=[detail, release]):
            self.assertEqual(c.scrape(c.Client(), URL), dict(ROW, version="v1.2", releaseDate="22 Oct, 2024"))
        release.xpath("//h1")[0].text = "Example (v1.3)"
        with patch.object(c.Client, "get", side_effect=[detail, release]), self.assertRaises(ValueError):
            c.scrape(c.Client(), URL)

    def test_deduplicate(self):
        older = dict(ROW, uploadDate="2024-01-01T00:00:00.000Z", uris=[URI + "x"])
        source = c.compile_source({"posts": {"one": older, "two": ROW}})
        self.assertEqual(source, {"name": c.NAME, "downloads": [ROW]})

    def test_invalid(self):
        invalid = [dict(ROW, title=" "), dict(ROW, fileSize="0 MB"), dict(ROW, uploadDate="bad"),
                   dict(ROW, uris=["https://example.test"])]
        for rows in [[], [ROW, ROW], *([x] for x in invalid)]:
            with self.assertRaises(ValueError):
                c.validate({"name": c.NAME, "downloads": rows})

    @patch("catalog.scrape", return_value=ROW)
    def test_resume(self, scrape):
        state = c.refresh(Fake(), {"posts": {}}, 1, 2, 10)
        self.assertEqual(state["nextPage"], 4)
        c.refresh(Fake(), state, 1, 3, 1)
        self.assertEqual(state["nextPage"], 5)
        self.assertEqual(scrape.call_count, 4)

    @patch("catalog.scrape", side_effect=TimeoutError)
    def test_preserve_on_failure(self, _):
        state = {"posts": {c.HOME + "1.html": copy.deepcopy(ROW)}}
        with self.assertRaises(RuntimeError):
            c.refresh(Fake(), state, 1, 1, 4)
        self.assertEqual(c.compile_source(state)["downloads"], [ROW])


if __name__ == "__main__":
    unittest.main()
