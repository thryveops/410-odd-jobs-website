#!/usr/bin/env python3
"""
Content integrity checks for the 410 Odd Jobs site.

Catches the mechanical class of error: duplicates, broken references,
counts that disagree with reality, platform labels that contradict the
badge they sit under.

It CANNOT verify that a photo shows the person its caption names. Only a
human opening the image can do that. See docs/CONTENT-CHECKLIST.md.

Usage:  python3 scripts/verify-content.py
Exit:   0 = clean, 1 = problems found
"""

import hashlib
import json
import os
import re
import sys
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
REVIEWS = os.path.join(ROOT, "reviews.html")
QUOTE = os.path.join(ROOT, "quote", "index.html")
JUNK = os.path.join(ROOT, "junk-removal", "index.html")
IMAGES = os.path.join(ROOT, "assets", "images")

PLATFORM_LOCATION = {
    "google": "Google Review",
    "facebook": "Facebook Recommendation",
}

failures = []
notes = []


def fail(msg):
    failures.append(msg)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def review_cards(html):
    """Every <div class="review-card"> with its platform, name and location."""
    cards = []
    for chunk in html.split('<div class="review-card">')[1:]:
        platform = re.search(r"review-platform platform-(\w+)", chunk)
        name = re.search(r'<p class="reviewer-name">([^<]*)</p>', chunk)
        location = re.search(r'<p class="reviewer-location">([^<]*)</p>', chunk)
        cards.append(
            {
                "platform": platform.group(1) if platform else None,
                "name": name.group(1).strip() if name else None,
                "location": location.group(1).strip() if location else None,
            }
        )
    return cards


def gallery_items(html, panel_id, stop_at):
    block = html.split(f'id="{panel_id}"')[1].split(stop_at)[0]
    imgs = re.findall(r'<img src="assets/images/([^"]+)"[^>]*alt="([^"]*)"', block)
    labels = re.findall(r'<div class="gallery-label">([^<]*)</div>', block)
    return imgs, labels


def check_reviews(index_html, reviews_html):
    cards = review_cards(reviews_html)
    total = len(cards)

    for card in cards:
        if not all((card["platform"], card["name"], card["location"])):
            fail(f"review card missing platform/name/location: {card}")

    # A card's location line must match the platform badge above it. This is
    # how two Nextdoor reviews once shipped wearing Facebook badges.
    for card in cards:
        expected = PLATFORM_LOCATION.get(card["platform"])
        if expected and card["location"] != expected:
            fail(
                f"{card['name']}: badge says {card['platform']} but location reads "
                f"{card['location']!r} (expected {expected!r})"
            )

    if re.search(r"Valleymede|Gray Rock Farm|[Nn]extdoor", reviews_html):
        fail("Nextdoor residue found in reviews.html")

    # Duplicate reviewers are allowed only on an explicit allowlist, because a
    # repeat customer is legitimate but an accidental copy-paste is not.
    allowed_repeats = {"Wade Kerns", "Denise Gibson"}
    repeats = {n for n, c in Counter(c["name"] for c in cards).items() if c > 1}
    for name in sorted(repeats - allowed_repeats):
        fail(f"duplicate reviewer {name!r} not on the allowlist")
    for name in sorted(allowed_repeats & repeats):
        notes.append(f"{name} appears twice (allowlisted: two distinct reviews)")

    # Identical review text under different names means something was pasted twice.
    texts = re.findall(r'<p class="review-text">(.*?)</p>', reviews_html, re.S)
    for text, count in Counter(t.strip() for t in texts).items():
        if count > 1:
            fail(f"identical review text appears {count}x: {text[:60]!r}...")

    # Counts are wrapped in data-review-count elements so one script can keep
    # them in sync. Unwrap them back to bare numbers first, so the patterns
    # below stay readable and keep matching whether or not a given spot is
    # tagged yet.
    def unwrap_counts(html):
        return re.sub(
            r"<([a-z]+)[^>]*\bdata-review-count(?![-\w])[^>]*>\s*(\d+)\s*</\1>",
            lambda m: m.group(2),
            html,
        )

    # Every stated count must equal the number of cards actually rendered.
    claims = [
        (REVIEWS, rf"Read {total} verified", "meta description"),
        (REVIEWS, rf"{total} verified reviews", "page subtitle"),
        # Matched by its label rather than its tag, since unwrapping the
        # count marker takes the <strong> with it.
        (REVIEWS, rf"{total}\s*<span>Total Reviews", "count badge"),
        (INDEX, rf"See All {total} Reviews", "homepage CTA"),
        # The Google Ads landing page repeats the count in its trust bar, so it
        # drifts out of sync the same way the others do.
        (QUOTE, rf"{total} verified reviews", "ads landing page trust bar"),
        # The junk removal ads page states it twice (hero trust bar and the
        # mid-page trust strip). Both are data-review-count tagged, so
        # update-review-count.py rewrites them together.
        (JUNK, rf"{total} verified reviews", "junk removal page trust bar"),
        # Homepage trust bar, above the three featured reviews.
        (INDEX, rf"{total} Reviews · Howard County", "homepage trust bar"),
    ]
    for path, pattern, where in claims:
        if not os.path.exists(path):
            continue
        if not re.search(pattern, unwrap_counts(read(path))):
            fail(f"{where}: does not state the real review count ({total})")

    # The ticker label says "...and N more", where N excludes the three
    # reviews featured above it. Off-by-three here reads as a miscount.
    featured = len(re.findall(r'<p class="review-text', read(INDEX)))
    rest = re.search(r"data-review-count-rest[^>]*>\s*(\d+)\s*<", read(INDEX))
    if rest and int(rest.group(1)) != total - featured:
        fail(
            f"homepage ticker says {rest.group(1)} more, but {total} total "
            f"minus {featured} featured is {total - featured}"
        )

    # The LocalBusiness aggregateRating on the homepage states the count in
    # JSON-LD, where none of the patterns above can see it. A schema that
    # disagrees with the page is a claim to Google that contradicts the claim
    # to the customer, so hold it to the same standard as the visible copy.
    schema = re.search(r'<script type="application/ld\+json">(.*?)</script>', index_html, re.S)
    if not schema:
        fail("index.html: LocalBusiness JSON-LD block is missing")
    else:
        try:
            data = json.loads(schema.group(1))
        except json.JSONDecodeError as exc:
            fail(f"index.html: LocalBusiness JSON-LD does not parse ({exc})")
        else:
            rating = data.get("aggregateRating", {})
            stated = rating.get("reviewCount")
            if stated is None:
                fail("LocalBusiness schema has no aggregateRating.reviewCount")
            elif int(stated) != total:
                fail(
                    f"schema aggregateRating.reviewCount is {stated} but "
                    f"{total} review cards exist"
                )
            else:
                notes.append(f"schema aggregateRating: {total} reviews, {rating.get('ratingValue')} stars")

    stale = re.findall(r"\b(\d{2})\+? (?:verified )?[Rr]eviews\b", reviews_html)
    for n in set(stale):
        if int(n) != total:
            fail(f"reviews.html claims {n} reviews but {total} cards exist")

    platforms = Counter(c["platform"] for c in cards)
    notes.append(f"{total} reviews: " + ", ".join(f"{v} {k}" for k, v in platforms.items()))


def check_gallery(index_html):
    panels = [
        ("Team", "panel-team", 'id="panel-ba"'),
        ("Before & After", "panel-ba", "gallery-footer"),
    ]
    for title, panel_id, stop in panels:
        imgs, labels = gallery_items(index_html, panel_id, stop)
        files = [f for f, _ in imgs]
        alts = [a for _, a in imgs]

        if len(files) != 12:
            fail(f"{title} panel has {len(files)} items, expected 12")

        for kind, values in (("file", files), ("label", labels), ("alt text", alts)):
            for value, count in Counter(values).items():
                if count > 1:
                    fail(f"{title} panel: duplicate {kind} {value!r} ({count}x)")

        # Two different filenames holding identical bytes render as a visible
        # duplicate even though every string in the markup is unique.
        by_hash = defaultdict(list)
        for name in files:
            path = os.path.join(IMAGES, name)
            if os.path.exists(path):
                with open(path, "rb") as fh:
                    by_hash[hashlib.sha256(fh.read()).hexdigest()].append(name)
        for group in by_hash.values():
            if len(group) > 1:
                fail(f"{title} panel: identical image content in {group}")

        notes.append(f"{title} panel: {len(files)} items, all labels and alts unique")


def check_references(index_html, reviews_html):
    refs = set(re.findall(r"assets/images/[A-Za-z0-9._-]+", index_html + reviews_html))
    for ref in sorted(refs):
        if not os.path.exists(os.path.join(ROOT, ref)):
            fail(f"broken image reference: {ref}")


def exif_orientation(path):
    """Return the EXIF orientation value, or None if absent/unparseable."""
    with open(path, "rb") as fh:
        data = fh.read(131072)
    marker = data.find(b"Exif\x00\x00")
    if marker == -1:
        return None
    tiff = marker + 6
    if len(data) < tiff + 8:
        return None
    endian = "<" if data[tiff : tiff + 2] == b"II" else ">"
    import struct

    try:
        (ifd_off,) = struct.unpack(endian + "I", data[tiff + 4 : tiff + 8])
        ifd = tiff + ifd_off
        (count,) = struct.unpack(endian + "H", data[ifd : ifd + 2])
        for i in range(count):
            entry = ifd + 2 + i * 12
            (tag,) = struct.unpack(endian + "H", data[entry : entry + 2])
            if tag == 0x0112:
                (value,) = struct.unpack(endian + "H", data[entry + 8 : entry + 10])
                return value
    except (struct.error, IndexError):
        return None
    return None


def check_orientation(index_html):
    """A rotation flag makes an otherwise-correct photo render sideways in some
    contexts. Only images the site actually renders matter."""
    used = set(re.findall(r"assets/images/([A-Za-z0-9._-]+)", index_html))
    for name in sorted(used):
        if not name.lower().endswith((".jpg", ".jpeg")):
            continue
        path = os.path.join(IMAGES, name)
        if not os.path.exists(path):
            continue
        value = exif_orientation(path)
        if value not in (None, 1):
            fail(f"{name}: EXIF orientation={value} (will render rotated; bake it in)")


def generated_pages():
    pages = [os.path.join(ROOT, "service-areas", "index.html"),
             os.path.join(ROOT, "holiday-cleanouts", "index.html"),
             os.path.join(ROOT, "faq", "index.html"),
             os.path.join(ROOT, "our-work", "index.html")]
    area_dir = os.path.join(ROOT, "service-areas")
    if os.path.isdir(area_dir):
        for slug in sorted(os.listdir(area_dir)):
            page = os.path.join(area_dir, slug, "index.html")
            if os.path.isfile(page):
                pages.append(page)
    return [p for p in pages if os.path.exists(p)]


def held_back_slugs():
    """Town slugs that data/pages.json keeps out of search for now."""
    with open(os.path.join(ROOT, "data", "pages.json"), encoding="utf-8") as fh:
        towns = json.load(fh)["towns"]
    return {t["slug"] for t in towns if not t.get("publish", False)}


def check_generated(reviews_html):
    """The town and holiday pages built by scripts/build-pages.py."""
    pages = generated_pages()
    if not pages:
        return
    total = len(review_cards(reviews_html))
    sitemap = read(os.path.join(ROOT, "sitemap.xml"))
    held = held_back_slugs()
    titles, metas = Counter(), Counter()
    linkable = set()

    for path in pages:
        rel = os.path.relpath(path, ROOT)
        url = "/" + os.path.dirname(rel).replace(os.sep, "/") + "/"
        html = read(path)

        # Stated review counts must match the real card count.
        for n in re.findall(r"data-review-count(?![-\w])[^>]*>\s*(\d+)\s*<", html):
            if int(n) != total:
                fail(f"{rel}: states {n} reviews but {total} cards exist")

        # Every image and internal link must resolve.
        for ref in set(re.findall(r'(?:src|srcset|href)="(/[^"#?]*)', html)):
            target = os.path.join(ROOT, ref.lstrip("/"))
            if not (os.path.isfile(target) or os.path.isfile(os.path.join(target, "index.html"))):
                fail(f"{rel}: broken reference {ref}")

        # Quoted reviews must be word-for-word what the customer wrote.
        for quote in re.findall(r'<div class="proof-card">.*?<p>(.*?)</p>', html, re.S):
            if quote not in reviews_html:
                fail(f"{rel}: quoted review not found verbatim in reviews.html: {quote[:50]!r}...")

        slug = os.path.basename(os.path.dirname(rel))
        in_sitemap = f"https://410oddjobs.com{url}" in sitemap
        noindexed = 'name="robots" content="noindex' in html
        if slug in held:
            # Held back: no sitemap entry, and a noindex tag so that deploying
            # the file cannot get it indexed ahead of its batch.
            if in_sitemap:
                fail(f"{rel}: held back by pages.json but still in sitemap.xml")
            if not noindexed:
                fail(f"{rel}: held back by pages.json but has no noindex tag")
        else:
            if not in_sitemap:
                fail(f"{rel}: {url} is missing from sitemap.xml")
            if noindexed:
                fail(f"{rel}: published but carries a noindex tag")
        linkable |= {ref for ref in re.findall(r'href="(/service-areas/[^"#?]+/)', html)}

        title = re.search(r"<title>(.*?)</title>", html)
        meta = re.search(r'<meta name="description" content="([^"]*)"', html)
        titles[title.group(1) if title else None] += 1
        metas[meta.group(1) if meta else None] += 1

    # Duplicate titles or descriptions are the clearest sign of templated
    # pages, which is exactly what these pages must not look like.
    for label, counter in (("title", titles), ("meta description", metas)):
        for value, count in counter.items():
            if value is None:
                fail(f"a generated page has no {label}")
            elif count > 1:
                fail(f"{count} generated pages share the same {label}: {value[:60]!r}")

    for ref in sorted(linkable):
        if os.path.basename(ref.rstrip("/")) in held:
            fail(f"a generated page links to held-back town page {ref}")

    index = read(os.path.join(ROOT, "index.html"))
    for ref in sorted(set(re.findall(r'href="(/service-areas/[^"#?]+/)', index))):
        if os.path.basename(ref.rstrip("/")) in held:
            fail(f"index.html links to held-back town page {ref}")

    live = len(pages) - sum(1 for p in pages
                            if os.path.basename(os.path.dirname(p)) in held)
    notes.append(f"{len(pages)} generated pages ({live} live, {len(held)} held back): "
                 "counts, links, reviews and sitemap ok")


def main():
    index_html = read(INDEX)
    reviews_html = read(REVIEWS)

    check_reviews(index_html, reviews_html)
    check_gallery(index_html)
    check_references(index_html, reviews_html)
    check_orientation(index_html)
    check_generated(reviews_html)

    for note in notes:
        print(f"  ok  {note}")

    if failures:
        print("\nCONTENT CHECK FAILED\n")
        for f in failures:
            print(f"  ✗ {f}")
        print(
            "\nA passing run does not mean captions name the right person. "
            "Open every image you touched."
        )
        return 1

    print("\nAll content checks passed.")
    print("Reminder: this cannot verify who is in a photo. Open every image you touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
