"""Build a Hydra source from IGG posts. Fetch HTML only, never run page scripts."""
import argparse
import http.cookiejar
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

from lxml import html

HOME = "https://igg-games.com/"
TORRENT = "https://pcgamestorrents.com/"
BRIDGE = "https://magnet.urlbluemedia.shop/"
NAME = "IGG-Games"
SIZE = r"(\d+(?:[.,]\d+)?)\s*([KMGT]B)"
BTIH = r"magnet:\?xt=urn:btih:([a-fA-F0-9]{40})(?=&|$)"
ERRORS = (ValueError, OSError, URLError, TimeoutError)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Client:
    def __init__(self):
        self.opener = build_opener(NoRedirect, HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.last = 0

    def get(self, url, ref=None):
        if not url.startswith((HOME, TORRENT, BRIDGE)) or any(c in url for c in "\r\n\\"):
            raise ValueError("foreign URL")
        headers = {"User-Agent": "IGG-Hydra-Catalog/1.0 (+https://github.com/3vrosmind/igg-hydra-source)"}
        if ref:
            headers["Referer"] = ref
        for attempt in range(3):
            time.sleep(max(0, self.last + 1 - time.monotonic()))
            self.last = time.monotonic()
            try:
                with self.opener.open(Request(url, headers=headers), timeout=20) as res:
                    if res.headers.get_content_type() != "text/html":
                        raise ValueError("unexpected content type")
                    data = res.read(3_000_001)
                    if not data or len(data) > 3_000_000:
                        raise ValueError("unexpected document size")
                    return html.fromstring(data.decode("utf-8", "replace"))
            except HTTPError as exc:
                if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                    raise
                wait = exc.headers.get("Retry-After", "")
                if wait.isdigit() and int(wait) > 90:
                    raise
                time.sleep(max(int(wait) if wait.isdigit() else 0, 5 * 2**attempt))
            except (URLError, TimeoutError):
                if attempt == 2:
                    raise
                time.sleep(3 * 2**attempt)


def clean(s):
    return " ".join(s.split())


def title(doc):
    return clean(re.sub(r"\s+Free Download\b", "", doc.xpath("string(.//h1[1])"), flags=re.I))


def stamp(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise ValueError("missing timezone")
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def listing(doc):
    posts = {}
    for article in doc.xpath("//article"):
        url = article.xpath("string(.//h2/a/@href)")
        if url.startswith(HOME) and url.endswith(".html"):
            posts[url] = article.xpath("string(.//meta[@property='dateModified']/@content)")
    if not posts:
        raise ValueError("empty listing")
    pages = [int(m[1]) for href in doc.xpath("//a[contains(@class,'page-numbers')]/@href")
             if (m := re.fullmatch(re.escape(HOME) + r"page/(\d+)/?", href))]
    return posts, max(pages, default=1)


def read_magnet(uri):
    match = re.match(BTIH, uri)
    if not match:
        raise ValueError("invalid magnet")
    name = parse_qs(urlsplit(uri).query).get("dn", [""])[0]
    # Keep the content identifier and display name. Never pass on arbitrary
    # tracker URLs, web seeds or other network targets supplied by third parties.
    result = "magnet:?xt=urn:btih:" + match[1].lower()
    if name:
        result += "&dn=" + quote(name[:240], safe="")
    return result


def resolve(client, link, ref):
    if link.startswith("magnet:?"):
        return read_magnet(link)
    if not link.startswith(BRIDGE + "url-generator.php?url="):
        raise ValueError("unknown link")
    page = client.get(link, ref)
    # Reproduce the public download button's URL formatting without executing JS.
    delay = int(page.xpath("string(//*[@id='countdown'])").strip())
    if not 1 <= delay <= 60:
        raise ValueError("unexpected countdown")
    script = page.xpath("string(//script[contains(., 'function generateDownloadUrl()')])")
    token = re.search(r"""function generateDownloadUrl\(\).{0,400}?['"]([a-zA-Z0-9+/=]{30,})['"]""", script, re.S)
    if not token or "/get-url.php?url=" not in script or len(token[1]) % 2:
        raise ValueError("unknown button format")
    value = token[1]
    middle = len(value) // 2
    param = value[middle - 5::-2] + value[middle + 4::2]
    time.sleep(delay + 0.25)
    result = client.get(BRIDGE + "get-url.php?url=" + param, link)
    return read_magnet(result.xpath("string(//input[starts-with(@value,'magnet:?')]/@value)"))


def field(doc, label):
    for p in doc.xpath("//article//p[span]"):
        value = clean(p.text_content())
        if value.lower().startswith(label.lower() + ":"):
            return value.split(":", 1)[1].strip()
    return ""


def version(name):
    m = re.search(r"(?i)\b(?:v(?:er(?:sion)?)?\.?\s*|build\s*#?\s*)\d[\w.-]*", name)
    return m[0] if m else None


def scrape(client, url):
    detail = client.get(url, HOME)
    game = title(detail)
    published = stamp(detail.xpath("string(//article/meta[@property='datePublished']/@content)"))
    date = field(detail, "Release Date")
    targets = [u for u in detail.xpath("//article//p/a/@href")
               if u.startswith(TORRENT) and u.endswith(".html")]
    if not targets or not game:
        raise ValueError("no linked release")
    release = client.get(targets[0], url)
    actual = title(release)
    if not actual or (version(game) and version(actual) and version(game) != version(actual)):
        raise ValueError("version mismatch")
    size = re.fullmatch(SIZE, field(release, "Release Size"), re.I)
    if not size:
        raise ValueError("no release size")
    links = [u for u in release.xpath("//article//p/a/@href")
             if u.startswith(("magnet:?", BRIDGE + "url-generator.php?url="))]
    if not links:
        raise ValueError("no magnet link")
    magnet = resolve(client, links[0], targets[0])
    return {"title": actual if version(actual) and not version(game) else game,
            "version": version(actual) or version(game), "releaseDate": date or None,
            "uploadDate": published, "fileSize": size[1].replace(",", ".") + " " + size[2].upper(),
            "uris": [magnet]}



def compile_source(state):
    rows = []
    seen = set()
    for item in sorted(state["posts"].values(), key=lambda r: (r["uploadDate"], r["title"]), reverse=True):
        uri, = item["uris"]
        identity = read_magnet(uri).split("&")[0]
        if identity in seen:
            continue
        seen.add(identity)
        rows.append({k: item[k] for k in ("title", "uploadDate", "fileSize", "uris")})
    source = {"name": NAME, "downloads": rows}
    validate(source)
    return source


def validate(source):
    if source.get("name") != NAME or not isinstance(source.get("downloads"), list) or not source["downloads"]:
        raise ValueError("missing source name or downloads")
    seen = set()
    for item in source["downloads"]:
        if not item["title"].strip() or len(item["title"]) > 512:
            raise ValueError("invalid title")
        if stamp(item["uploadDate"]) != item["uploadDate"]:
            raise ValueError("invalid upload date")
        size = re.fullmatch(SIZE, item["fileSize"])
        if not size or float(size[1]) <= 0:
            raise ValueError("invalid size")
        uri, = item["uris"]
        identity = read_magnet(uri).split("&")[0]
        if read_magnet(uri) != uri or identity in seen:
            raise ValueError("noncanonical or duplicate URI")
        seen.add(identity)


def save(path, data):
    path = Path(path)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    tmp.replace(path)


def refresh(client, state, recent, pages, limit):
    end = time.monotonic() + 40 * 60
    first, last = listing(client.get(HOME))
    cursor = max(recent + 1, state.get("nextPage", recent + 1))
    if cursor > last:
        cursor = recent + 1
    posts = state["posts"]
    retry = state.setdefault("retry", {})
    attempted = set()
    successes = 0
    errors = 0

    def process(batch):
        nonlocal successes, errors
        for url, modified in batch.items():
            if url in attempted or (modified and posts.get(url, {}).get("modified") == modified):
                continue
            if len(attempted) >= limit or time.monotonic() >= end:
                return False
            attempted.add(url)
            try:
                record = scrape(client, url)
                validate({"name": NAME, "downloads": [record]})
                posts[url] = dict(record, modified=modified)
                successes += 1
                retry.pop(url, None)
            except ERRORS as exc:
                errors += 1
                reason = "HTTP " + str(exc.code) if isinstance(exc, HTTPError) else type(exc).__name__
                if isinstance(exc, ValueError):
                    reason += " " + str(exc)[:60]
                print(f"Skipped {url} ({reason})", flush=True)
                old = retry.pop(url, {})
                tries = old.get("tries", 0) + 1 if old.get("modified") == modified else 1
                if tries < 4:
                    retry[url] = {"modified": modified, "tries": tries}
                if isinstance(exc, HTTPError) and exc.code == 429:
                    raise RuntimeError("rate limited, keeping last snapshot") from None
        return True

    def get_page(number):
        if number == 1:
            return first
        data, _ = listing(client.get(HOME + "page/" + str(number)))
        if data == first:
            raise ValueError("pagination returned home page")
        return data

    pending = {u: r["modified"] for u, r in list(retry.items())[:5]}
    for number in range(1, min(recent, last) + 1):
        if not process(get_page(number)):
            break
    else:
        if process(pending):
            for number in range(cursor, min(cursor + pages, last + 1)):
                if not process(get_page(number)):
                    break
                state["nextPage"] = number + 1 if number < last else recent + 1
    print(f"Updated {successes}, skipped {errors}, stored {len(posts)}, "
          f"next archive page {state.get('nextPage', cursor)} of {last}")
    if errors and not successes:
        raise RuntimeError("all attempted posts failed, keeping last snapshot")
    return state


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--recent", type=int, default=3)
    cli.add_argument("--pages", type=int, default=12)
    cli.add_argument("--limit", type=int, default=160)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    if min(args.recent, args.limit) < 1 or args.pages < 0:
        cli.error("invalid scan bounds")
    db = Path("catalog.json")
    out = Path("hydra.json")
    if out.exists() and not db.exists():
        raise ValueError("missing catalog state")
    state = json.loads(db.read_text(encoding="utf8")) if db.exists() else {"posts": {}}
    if args.check:
        source = json.loads(out.read_text(encoding="utf8"))
        validate(source)
        if source != compile_source(state):
            raise ValueError("published JSON differs from catalog")
        print(f"Validated {len(source['downloads'])} downloads")
        return
    refresh(Client(), state, args.recent, args.pages, args.limit)
    source = compile_source(state)
    save(db, state)
    save(out, source)


if __name__ == "__main__":
    main()
