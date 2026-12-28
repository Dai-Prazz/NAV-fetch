import re
from dataclasses import dataclass
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright


@dataclass(frozen=True)
class NavTarget:
    code: str
    url: str
    output_file: str
    wait_selector: str
    href_contains: str | None = None
    title_match: str | None = None


TARGETS = [
    NavTarget(
        code="SSIS",
        url="https://www.siddharthacapital.com/",
        output_file="ssis_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        title_match="SSIS",
    ),
    NavTarget(
        code="NFCF",
        url="https://nabilinvest.com.np/",
        output_file="nfcf_nav.txt",
        wait_selector=".current-nav-value",
        href_contains="nabil-flexi-cap-fund",
        title_match="NFCF",
    ),
    NavTarget(
        code="SSF",
        url="https://www.siddharthacapital.com/",  # Update if SSF lives on another portal/page
        output_file="ssf_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        href_contains="ssf",
        title_match="SSF",
    ),
]


def extract_nav(html: str, target: NavTarget) -> float | None:
    soup = BeautifulSoup(html, "html.parser")
    container = None

    # 1. Match by anchor href (handles Nabil-style <a> tickers)
    if target.href_contains:
        for anchor in soup.find_all("a", href=True):
            if target.href_contains.lower() in anchor["href"].lower():
                container = anchor
                break

    # 2. Match by .current-nav container + title (handles Siddhartha-style divs)
    if container is None and target.title_match:
        for box in soup.find_all(["div", "a"], class_="current-nav"):
            title_elem = box.find(class_="current-nav-title")
            if title_elem and target.title_match in title_elem.get_text():
                container = box
                break

    # 3. Fallback: search title text directly
    if container is None and target.title_match:
        title_node = soup.find(
            string=lambda t: t and target.title_match in t
        )
        if title_node:
            container = title_node.find_parent(["a", "div"]) or title_node.parent

    if container is None:
        return None

    value_elem = container.find(class_="current-nav-value")
    if not value_elem:
        return None

    match = re.search(r"\d+(?:\.\d+)?", value_elem.get_text(strip=True))
    return float(match.group(0)) if match else None


def main() -> None:
    html_by_url: dict[str, str] = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        for target in TARGETS:
            if target.url not in html_by_url:
                page.goto(target.url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_selector(target.wait_selector, timeout=15000)
                html_by_url[target.url] = page.content()

        browser.close()

    for target in TARGETS:
        nav = extract_nav(html_by_url[target.url], target)
        if nav is not None:
            with open(target.output_file, "w", encoding="utf-8") as f:
                f.write(f"{nav}\n")
            print(f"Wrote {target.code} NAV ({nav}) -> {target.output_file}")
        else:
            print(f"Could not locate {target.code} NAV on {target.url}")


if __name__ == "__main__":
    main()
