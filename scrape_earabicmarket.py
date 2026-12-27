"""
Scraper for Saudi Arabia Business Directory - earabicmarket.com
Uses Playwright (headless Chromium) to read directory cards.

Install:
    pip install playwright beautifulsoup4 lxml
    playwright install chromium

Run:
    python scrape_earabicmarket.py
"""

import csv
import json
import re
import sys
import time
from urllib.parse import urljoin, urlsplit

from lxml.html import fromstring
from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

# ── Config ────────────────────────────────────────────────────────────────────
START_URL   = "https://www.earabicmarket.com/en/companies/saudi-arabia/all/search?order=05teNvEVbrc%3d"
BASE_URL    = "https://www.earabicmarket.com"
DELAY       = 2.5          # seconds between pages
MAX_PAGES   = 999
OUTPUT_CSV  = "saudi_arabia_companies.csv"
OUTPUT_JSON = "saudi_arabia_companies.json"
SAVE_JSON   = True
DEBUG_HTML  = "debug_page1.html"
DEBUG_SHOT  = "debug_page1.png"
# ─────────────────────────────────────────────────────────────────────────────

FIELDNAMES = [
    "name", "description",
    "city", "country", "address", "phone", "website", "logo_url",
]


def parse_companies(html: str) -> list[dict]:
    # Current ASP.NET cards and the previous template use different names.
    doc = fromstring(html)
    fields = {el.get("id"): el for el in doc.xpath('//*[@id]')}
    companies, seen = [], set()
    for key, element in fields.items():
        match = re.fullmatch(r"dlCompanies_lblCompany(?:Name)?_(\d+)", key)
        if not match or match[1] in seen:
            continue
        name = element.text_content().strip()
        if not name:
            continue
        seen.add(match[1])

        def field(*suffixes, attr=None):
            for suffix in suffixes:
                el = fields.get(f"dlCompanies_{suffix}_{match[1]}")
                if el is not None:
                    return (el.get(attr, "") if attr else el.text_content()).strip()
            return ""

        logo = field("imgCompanyLogo", "imgLogo", attr="src")
        companies.append({
            "name": name, "description": field("lblDescription"),
            "city": field("lblCity"), "country": field("Label1"),
            "address": field("lblAddress"), "phone": field("lblTelephone"),
            "website": field("lnkWebSite"),
            "logo_url": urljoin(BASE_URL, logo) if logo else "",
        })
    return companies


def get_next_url(html: str, current_url: str) -> str | None:
    for a in fromstring(html).xpath('//a[@href]'):
        if a.text_content().strip() in (">", "›", "Next"):
            url = urljoin(current_url, a.get("href"))
            if url != current_url and urlsplit(url)[:3] == urlsplit(START_URL)[:3]:
                return url
    return None


def dump_debug(page, html: str | None = None) -> None:
    try:
        page.screenshot(path=DEBUG_SHOT, full_page=True)
        with open(DEBUG_HTML, "w", encoding="utf-8") as f:
            f.write(html if html is not None else page.content())
        print(f"  [DEBUG] Saved {DEBUG_SHOT} and {DEBUG_HTML}")
    except Exception as e:
        print(f"  [DEBUG] Failed to save debug artifacts: {e}")


def scrape_all() -> list[dict]:
    all_companies: list[dict] = []

    print("Starting scrape of Saudi Arabia Business Directory")
    print(f"  Start URL : {START_URL}")
    print(f"  Max pages : {MAX_PAGES}\n")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
        visited = set()
        page = context.new_page()

        url  = START_URL
        pnum = 1

        while url and url not in visited and pnum <= MAX_PAGES:
            visited.add(url)
            print(f"  Page {pnum:>3}: {url}")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(2000)
                page.wait_for_selector("[id^='dlCompanies_lblCompanyName_'], [id^='dlCompanies_lblCompany_']", timeout=30_000)
            except PWTimeout:
                print("  [WARN] Timeout waiting for content — trying anyway")
                if pnum == 1:
                    dump_debug(page)
            except Exception as e:
                print(f"  [ERROR] {e}")
                if pnum == 1:
                    dump_debug(page)
                break

            html = page.content()
            companies = parse_companies(html)

            if not companies:
                print("  No companies found — end of results.")
                if pnum == 1:
                    dump_debug(page, html)
                break

            all_companies.extend(companies)
            print(f"           → {len(companies)} companies  (total: {len(all_companies)})")

            next_url = get_next_url(html, url)
            pnum += 1
            url = next_url

            if url:
                time.sleep(DELAY)

        browser.close()

    return all_companies


def save_csv(companies: list[dict], path: str) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(companies)
    print(f"\n✓ CSV  → {path}  ({len(companies)} rows)")


def save_json_file(companies: list[dict], path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(companies, f, ensure_ascii=False, indent=2)
    print(f"✓ JSON → {path}")


if __name__ == "__main__":
    companies = scrape_all()

    if not companies:
        print("\nNo companies scraped.")
        sys.exit(1)

    save_csv(companies, OUTPUT_CSV)
    if SAVE_JSON:
        save_json_file(companies, OUTPUT_JSON)

    print(f"\nDone. {len(companies)} companies total.")
