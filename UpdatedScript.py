import re
from dataclasses import dataclass
from bs4 import BeautifulSoup
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


@dataclass(frozen=True)
class NavTarget:
    code: str
    url: str
    output_file: str
    wait_selector: str
    href_contains: str | None = None
    title_match: str | None = None
    required: bool = False


TARGETS = [
    NavTarget(
        code="SSIS",
        url="https://www.siddharthacapital.com/",
        output_file="ssis_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        title_match="SSIS",
        required=True,
    ),
    NavTarget(
        code="NFCF",
        url="https://nabilinvest.com.np/",
        output_file="nfcf_nav.txt",
        wait_selector=".current-nav-value",
        href_contains="nabil-flexi-cap-fund",
        title_match="NFCF",
        required=False,
    ),
    NavTarget(
        code="SSF",
        url="https://www.siddharthacapital.com/",  # Update if SSF lives on another page
        output_file="ssf_nav.txt",
        wait_selector=".current-nav-value, .current-nav",
        href_contains="ssf",
        title_match="SSF",
        required=False,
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


def dump_debug_snippet(code: str, html: str) -> None:
    soup = BeautifulSoup(html, "html.parser")
    snippets = [
        el.get_text(" ", strip=True)
        for el in soup.select("a[href*='nav'], a[href*='fund'], .current-nav, .current-nav-value")
    ][:10]
    print(f"[DEBUG {code}] html_len={len(html)} sample_matches={snippets}")


def main() -> None:
    html_by_url: dict[str, str | None] = {}
    missing_required: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        )
        page = context.new_page()

        for target in TARGETS:
            if target.url in html_by_url:
                continue
            try:
                page.goto(target.url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_selector(target.wait_selector, timeout=20000)
                page.wait_for_timeout(1500)
                html_by_url[target.url] = page.content()
            except PlaywrightTimeoutError:
                print(f"Timeout waiting for selector on {target.url}; capturing partial HTML.")
                html_by_url[target.url] = page.content()
            except Exception as exc:
                print(f"Failed to load {target.url}: {exc}")
                html_by_url[target.url] = None

        browser.close()

    for target in TARGETS:
        html = html_by_url.get(target.url)
        if not html:
            print(f"No HTML available for {target.code} ({target.url})")
            if target.required:
                missing_required.append(target.code)
            continue

        nav = extract_nav(html, target)
        if nav is not None:
            with open(target.output_file, "w", encoding="utf-8") as f:
                f.write(f"{nav}\n")
            print(f"Wrote {target.code} NAV ({nav}) -> {target.output_file}")
        else:
            print(f"Could not locate {target.code} NAV on {target.url}")
            dump_debug_snippet(target.code, html)
            if target.required:
                missing_required.append(target.code)

    if missing_required:
        raise SystemExit(f"Missing required NAV targets: {', '.join(missing_required)}")


if __name__ == "__main__":
    main()
