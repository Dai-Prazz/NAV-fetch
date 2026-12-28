import re
from dataclasses import dataclass
from bs4 import BeautifulSoup
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

NFCF_DETAIL_URL = (
    "https://nabilinvest.com.np/investment-banking/mutual-funds/nabil-flexi-cap-fund/"
)


@dataclass(frozen=True)
class NavTarget:
    code: str
    urls: tuple[str, ...]
    output_file: str
    wait_selector: str
    href_contains: str | None = None
    title_match: str | None = None
    required: bool = False


TARGETS = [
    NavTarget(
        code="SSIS",
        urls=("https://www.siddharthacapital.com/",),
        output_file="ssis_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        title_match="SSIS",
        required=True,
    ),
    NavTarget(
        code="NFCF",
        urls=("https://nabilinvest.com.np/", NFCF_DETAIL_URL),
        output_file="nfcf_nav.txt",
        wait_selector=".current-nav-value",
        href_contains="nabil-flexi-cap-fund",
        title_match="NFCF",
        required=False,
    ),
    NavTarget(
        code="SSF",
        urls=("https://www.siddharthacapital.com/",),
        output_file="ssf_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        href_contains="ssf",
        title_match="SSF",
        required=False,
    ),
]


def safe_page_content(page: Page, attempts: int = 5) -> str | None:
    for attempt in range(1, attempts + 1):
        try:
            page.wait_for_load_state("load", timeout=10000)
        except PlaywrightTimeoutError:
            pass

        try:
            return page.content()
        except PlaywrightError as exc:
            if "navigating and changing the content" in str(exc) and attempt < attempts:
                page.wait_for_timeout(1000 * attempt)
                continue
            raise
    return None


def _parse_nav_from_container(container) -> float | None:
    value_elem = container.find(class_="current-nav-value")
    if not value_elem:
        return None
    match = re.search(r"\d+(?:\.\d+)?", value_elem.get_text(strip=True))
    return float(match.group(0)) if match else None


def extract_nav(html: str, target: NavTarget) -> float | None:
    soup = BeautifulSoup(html, "html.parser")

    # 1. Anchor with matching href AND a .current-nav-value child (skips menu links)
    if target.href_contains:
        for anchor in soup.find_all("a", href=True):
            if target.href_contains.lower() in anchor["href"].lower():
                nav = _parse_nav_from_container(anchor)
                if nav is not None:
                    return nav

    # 2. Any .current-nav-* anchor/div whose title matches (handles href="#" tickers)
    if target.title_match:
        for box in soup.find_all(["a", "div"]):
            title_elem = box.find(class_="current-nav-title")
            if title_elem and target.title_match.lower() in title_elem.get_text().lower():
                nav = _parse_nav_from_container(box)
                if nav is not None:
                    return nav

    # 3. Detail-page text fallback for NFCF
    if target.code == "NFCF":
        text = " ".join(soup.get_text(" ", strip=True).split())
        for pattern in (
            r"NFCF\s+(?:Daily|Current)\s+NAV\s*:?\s*(\d+(?:\.\d+)?)",
            r"NAV\s+as\s+on\s+\d{4}-\d{2}-\d{2}\s+NAV\s+(\d+(?:\.\d+)?)",
        ):
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                return float(m.group(1))

    return None


def main() -> None:
    html_cache: dict[str, str | None] = {}
    missing_required: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            ),
        )
        page = context.new_page()

        for target in TARGETS:
            nav: float | None = None
            for url in target.urls:
                if url not in html_cache:
                    try:
                        page.goto(url, wait_until="domcontentloaded", timeout=45000)
                        try:
                            page.wait_for_selector(target.wait_selector, timeout=20000)
                        except PlaywrightTimeoutError:
                            pass
                        try:
                            page.wait_for_load_state("networkidle", timeout=10000)
                        except PlaywrightTimeoutError:
                            pass
                        html_cache[url] = safe_page_content(page)
                    except Exception as exc:
                        print(f"[{target.code}] error loading {url}: {exc}")
                        html_cache[url] = None

                html = html_cache[url]
                if not html:
                    continue

                nav = extract_nav(html, target)
                if nav is not None:
                    with open(target.output_file, "w", encoding="utf-8") as f:
                        f.write(f"{nav}\n")
                    print(f"Wrote {target.code} NAV ({nav}) from {url} -> {target.output_file}")
                    break

            if nav is None:
                print(f"Could not locate {target.code} NAV across {target.urls}")
                if target.required:
                    missing_required.append(target.code)

        browser.close()

    if missing_required:
        raise SystemExit(f"Missing required NAV targets: {', '.join(missing_required)}")


if __name__ == "__main__":
    main()
