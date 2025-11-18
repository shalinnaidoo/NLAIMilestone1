import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
import typer
from bs4 import BeautifulSoup, Tag
from dateutil import parser as dateparser
from rich import print
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Scrape a Kuvera mutual fund page and store normalized JSON with source URL.")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; MF-FAQ-Scraper/1.0)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def normalize_ws(text: Optional[str]) -> Optional[str]:
    if text is None:
        return None
    return re.sub(r"\s+", " ", text).strip()


def parse_currency_number(text: str) -> Optional[str]:
    """
    Return a normalized representation for display (keep commas, currency symbol).
    We avoid converting to float to preserve exactness as shown on source page.
    """
    if not text:
        return None
    return normalize_ws(text)


def extract_text_by_label(soup: BeautifulSoup, label_regex: str) -> Optional[str]:
    """
    Search for an element whose text matches label_regex and return nearby value text.
    This is heuristic and tailored for the Kuvera scheme page layout.
    """
    label = soup.find(text=re.compile(label_regex, flags=re.I))
    if not label:
        return None
    # Try parent container and look for a sibling containing the value
    node = label if isinstance(label, Tag) else None
    parent = (label.parent if hasattr(label, "parent") else None) or (node.parent if node else None)
    if not parent:
        return None
    # Look ahead in siblings for a text value (skip empty/label repeats)
    for sib in parent.next_siblings:
        if isinstance(sib, Tag):
            text = normalize_ws(sib.get_text(" ", strip=True))
            if text and not re.search(label_regex, text, flags=re.I):
                return text
        else:
            text = normalize_ws(str(sib))
            if text and not re.search(label_regex, text, flags=re.I):
                return text
    # Fallback: the label's parent might contain two spans/divs (label + value)
    texts = [normalize_ws(t) for t in parent.stripped_strings]
    if texts and len(texts) >= 2:
        # return last piece as value
        return texts[-1]
    return None


def extract_header_values(soup: BeautifulSoup) -> Dict[str, Optional[str]]:
    """
    Extract top-of-page summary values like Name, NAV, AUM, TER, Risk.
    """
    result: Dict[str, Optional[str]] = {
        "name": None,
        "nav": None,
        "aum": None,
        "ter": None,
        "risk": None,
    }
    # Name: The page contains a main H1 with scheme name
    h1 = soup.find(["h1", "h2"], string=re.compile(r"Direct Plan|Growth|Fund", re.I))
    if h1:
        result["name"] = normalize_ws(h1.get_text(" ", strip=True))

    # NAV - look for 'NAV' label and a value like ₹92.1580
    nav_label = soup.find(string=re.compile(r"^\s*NAV\s*$", re.I))
    if nav_label:
        # The value might be near the label within the same section/card
        container = nav_label.parent if hasattr(nav_label, "parent") else None
        if container:
            # Collect following text in container
            text = normalize_ws(container.get_text(" ", strip=True))
            # Try to find currency-like token in this container text
            m = re.search(r"(₹\s?[0-9][\d,]*\.\d+|INR\s?[0-9][\d,]*\.\d+)", text, flags=re.I)
            if m:
                result["nav"] = m.group(1).replace(" ", "")
        if not result["nav"]:
            # broader search
            m = soup.find(string=re.compile(r"(₹\s?[0-9][\d,]*\.\d+)"))
            if m:
                result["nav"] = normalize_ws(m)

    # AUM - look for 'AUM' and a value like '2,017 Cr'
    aum_label = soup.find(string=re.compile(r"^\s*AUM\s*$", re.I))
    if aum_label and hasattr(aum_label, "parent"):
        text = normalize_ws(aum_label.parent.get_text(" ", strip=True))
        m = re.search(r"([0-9][\d,]*\s*Cr)", text, flags=re.I)
        if m:
            result["aum"] = m.group(1)

    # TER (expense ratio) - look for 'TER' or 'Expense ratio'
    ter_label = soup.find(string=re.compile(r"\b(TER|Expense\s*ratio)\b", re.I))
    if ter_label and hasattr(ter_label, "parent"):
        text = normalize_ws(ter_label.parent.get_text(" ", strip=True))
        m = re.search(r"(\d+(\.\d+)?\s*%)", text)
        if m:
            result["ter"] = m.group(1)

    # Risk
    risk_label = soup.find(string=re.compile(r"^\s*Risk\s*$", re.I))
    if risk_label and hasattr(risk_label, "parent"):
        text = normalize_ws(risk_label.parent.get_text(" ", strip=True))
        # Expect something like 'Very High Risk'
        m = re.search(r"(Low|Moderately Low|Moderate|Moderately High|High|Very High)\s+Risk", text, re.I)
        if m:
            result["risk"] = normalize_ws(m.group(0))
        else:
            # Sometimes shown separately; try nearby siblings
            parent = risk_label.parent
            for sib in parent.next_siblings:
                if isinstance(sib, Tag):
                    t = normalize_ws(sib.get_text(" ", strip=True))
                    if t and re.search(r"Risk", t, re.I):
                        result["risk"] = t
                        break
    return result


def extract_other_information(soup: BeautifulSoup) -> Dict[str, Optional[str]]:
    """
    Parse 'Other information' box for minimum SIP, minimum lumpsum, additional lumpsum, portfolio turnover,
    lock-in period, exit load.
    """
    fields = {
        "minimum_sip": None,
        "minimum_lumpsum": None,
        "additional_lumpsum": None,
        "portfolio_turnover": None,
        "lock_in_period": None,
        "exit_load": None,
    }
    # Find section by header text
    header = soup.find(string=re.compile(r"^\s*Other information\s*$", re.I))
    if not header:
        # fallback: scan whole page for common labels
        text = soup.get_text(" ", strip=True)
        pass
    container = header.parent if header and hasattr(header, "parent") else None
    section = container.parent if container else None
    scope = section or soup
    # Extract by labels appearing on page snippet
    mapping = {
        "minimum_sip": r"Minimum\s+SIP",
        "minimum_lumpsum": r"Minimum\s+lumpsum",
        "additional_lumpsum": r"Additional\s+lumpsum",
        "portfolio_turnover": r"Portfolio\s+turnover",
        "lock_in_period": r"Lock-?in\s+period",
        "exit_load": r"Exit\s+load",
    }
    for key, pattern in mapping.items():
        value = extract_text_by_label(scope, pattern)
        if value:
            fields[key] = value
    return fields


def extract_fund_objective(soup: BeautifulSoup) -> Optional[str]:
    node = soup.find(string=re.compile(r"^\s*Fund objective\s*$", re.I))
    if not node:
        return None
    parent = node.parent if hasattr(node, "parent") else None
    section = parent.parent if parent else None
    container = section or parent
    if not container:
        return None
    # Next block might be description text
    # Collect text after the header up to a reasonable boundary
    texts = []
    for sib in (parent.next_siblings if parent else []):
        if isinstance(sib, Tag):
            t = normalize_ws(sib.get_text(" ", strip=True))
            if t:
                texts.append(t)
                if len(" ".join(texts)) > 500:
                    break
    return texts[0] if texts else None


def extract_fund_managers(soup: BeautifulSoup) -> List[str]:
    node = soup.find(string=re.compile(r"^\s*Fund manager\(s\)\s*$", re.I))
    managers: List[str] = []
    if not node:
        return managers
    parent = node.parent if hasattr(node, "parent") else None
    if not parent:
        return managers
    text = normalize_ws(parent.get_text(" ", strip=True))
    # Names are often listed after the label
    # Remove the 'Fund manager(s)' label text
    text = re.sub(r"^\s*Fund manager\(s\)\s*", "", text, flags=re.I)
    # Split by separators
    for part in re.split(r",|\band\b|•|\u2022|\|", text):
        name = normalize_ws(part)
        if name:
            managers.append(name)
    # Deduplicate preserving order
    seen = set()
    uniq: List[str] = []
    for m in managers:
        if m not in seen:
            uniq.append(m)
            seen.add(m)
    return uniq


def extract_top_holdings(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    node = soup.find(string=re.compile(r"^\s*Top holdings\s*$", re.I))
    holdings: List[Dict[str, Any]] = []
    if not node:
        return holdings
    container = node.parent if hasattr(node, "parent") else None
    section = container.parent if container else None
    scope = section or container
    if not scope:
        return holdings
    # Look for list items or table-like blocks under this section
    cards = scope.find_all(["li", "div", "tr"])
    for c in cards:
        text = normalize_ws(c.get_text(" ", strip=True))
        if not text:
            continue
        # Pattern: "<NAME> <PERCENT>%"
        m = re.search(r"(.+?)\s+(\d+(\.\d+)?)\s*%", text)
        if m:
            name = normalize_ws(m.group(1))
            weight = m.group(2) + "%"
            if name and not re.search(r"Top holdings", name, re.I):
                holdings.append({"name": name, "weight": weight})
    # Deduplicate by name
    seen = set()
    uniq: List[Dict[str, Any]] = []
    for h in holdings:
        if h["name"] not in seen:
            uniq.append(h)
            seen.add(h["name"])
    return uniq


def extract_industry_exposure(soup: BeautifulSoup) -> List[Dict[str, Any]]:
    node = soup.find(string=re.compile(r"^\s*Top industry exposure\s*$", re.I))
    sectors: List[Dict[str, Any]] = []
    if not node:
        return sectors
    container = node.parent if hasattr(node, "parent") else None
    section = container.parent if container else None
    scope = section or container
    if not scope:
        return sectors
    items = scope.find_all(["li", "div", "tr"])
    for it in items:
        text = normalize_ws(it.get_text(" ", strip=True))
        if not text:
            continue
        m = re.search(r"(.+?)\s+(\d+(\.\d+)?)\s*%", text)
        if m:
            sector = normalize_ws(m.group(1))
            weight = m.group(2) + "%"
            if sector and not re.search(r"Top industry exposure", sector, re.I):
                sectors.append({"sector": sector, "weight": weight})
    # Deduplicate
    seen = set()
    uniq: List[Dict[str, Any]] = []
    for s in sectors:
        key = s["sector"].lower()
        if key not in seen:
            uniq.append(s)
            seen.add(key)
    return uniq


def extract_benchmark(soup: BeautifulSoup) -> Optional[str]:
    # Try to find explicit 'Benchmark' label
    val = extract_text_by_label(soup, r"^\s*Benchmark\s*$")
    if val:
        return val
    # Fallback: search for 'benchmark' word near a name
    text = soup.get_text(" ", strip=True)
    m = re.search(r"Benchmark\s*:\s*([A-Za-z0-9 \-\&\(\)\/]+)", text, flags=re.I)
    if m:
        return normalize_ws(m.group(1))
    return None


def extract_faqs(soup: BeautifulSoup) -> List[Dict[str, str]]:
    faqs: List[Dict[str, str]] = []
    # Locate FAQs section header
    faq_header = soup.find(["h2", "h3"], class_=re.compile(r"mf-detail-faq-title")) or soup.find(
        string=re.compile(r"^\s*FAQs\s*$", re.I)
    )
    if not faq_header:
        return faqs
    header_parent = faq_header if isinstance(faq_header, Tag) else getattr(faq_header, "parent", None)
    container = header_parent.parent if header_parent else None
    scope = container or header_parent or soup
    # Pattern in Kuvera: each FAQ is an accordion block
    accordions = scope.find_all("div", class_=re.compile(r"\bb-mf-accordion-container\b"))
    for acc in accordions:
        # Question
        qnode = acc.find("div", class_=re.compile(r"\bb-accordion-component-title\b"))
        qtext = normalize_ws(qnode.get_text(" ", strip=True)) if qnode else None
        # Answer is typically in the next sibling container with class 'b-mf-answer'
        ans_text = None
        parent = acc.parent
        if parent:
            # Look for a sibling after the accordion that contains b-mf-answer
            for sib in acc.next_siblings:
                if isinstance(sib, Tag):
                    ans = sib.find("div", class_=re.compile(r"\bb-mf-answer\b"))
                    if ans:
                        ans_text = normalize_ws(ans.get_text(" ", strip=True))
                        break
        if qtext and ans_text and len(qtext) > 8:
            faqs.append({"question": qtext, "answer": ans_text})
    # Fallback: if none found, try generic header+paragraph pairing within the scope
    if not faqs:
        for block in scope.find_all(["h3", "h4", "button", "summary"]):
            qtext = normalize_ws(block.get_text(" ", strip=True))
            if not qtext or len(qtext) < 8:
                continue
            ans_text = None
            for sib in block.next_siblings:
                if isinstance(sib, Tag):
                    t = normalize_ws(sib.get_text(" ", strip=True))
                    if t and t != qtext:
                        ans_text = t
                        break
            if ans_text:
                faqs.append({"question": qtext, "answer": ans_text})
    # Deduplicate by question
    seen = set()
    uniq: List[Dict[str, str]] = []
    for qa in faqs:
        if qa["question"] not in seen:
            uniq.append(qa)
            seen.add(qa["question"])
    return uniq


def build_record(
    url: str,
    html: str,
    soup: BeautifulSoup,
) -> Dict[str, Any]:
    fetched_at = datetime.now(timezone.utc).isoformat()
    content_hash = sha256_text(re.sub(r"\s+", " ", soup.get_text(" ", strip=True)))

    header = extract_header_values(soup)
    other = extract_other_information(soup)
    objective = extract_fund_objective(soup)
    managers = extract_fund_managers(soup)
    holdings = extract_top_holdings(soup)
    sectors = extract_industry_exposure(soup)
    benchmark = extract_benchmark(soup)
    faqs = extract_faqs(soup)

    record: Dict[str, Any] = {
        "source_url": url,
        "fetched_at": fetched_at,
        "content_hash": content_hash,
        "scheme": {
            "name": header.get("name"),
            "nav": header.get("nav"),
            "aum": header.get("aum"),
            "expense_ratio": header.get("ter"),  # TER on Kuvera page
            "risk": header.get("risk"),
            "benchmark": benchmark,
        },
        "other_information": {
            "minimum_sip": other.get("minimum_sip"),
            "minimum_lumpsum": other.get("minimum_lumpsum"),
            "additional_lumpsum": other.get("additional_lumpsum"),
            "portfolio_turnover": other.get("portfolio_turnover"),
            "lock_in_period": other.get("lock_in_period"),
            "exit_load": other.get("exit_load"),
        },
        "fund_objective": objective,
        "fund_managers": managers,
        "top_holdings": holdings,
        "top_industry_exposure": sectors,
        "faqs": faqs,
    }
    return record


def validate_expectations(record: Dict[str, Any], expect: Dict[str, Optional[str]]) -> List[str]:
    errors: List[str] = []
    scheme = record.get("scheme", {})
    checks = [
        ("name", scheme.get("name"), expect.get("name")),
        ("nav", scheme.get("nav"), expect.get("nav")),
        ("aum", scheme.get("aum"), expect.get("aum")),
        ("risk", scheme.get("risk"), expect.get("risk")),
    ]
    for field, got, want in checks:
        if want is None:
            continue
        if got is None:
            errors.append(f"{field}: missing (expected {want})")
        else:
            # Loose equality: strip spaces
            if normalize_ws(got) != normalize_ws(want):
                errors.append(f"{field}: got {got} != expected {want}")
    return errors


def ensure_dirs(slug: str) -> Tuple[str, str]:
    raw_dir = os.path.join("data", "raw")
    json_dir = os.path.join("data", "json")
    os.makedirs(raw_dir, exist_ok=True)
    os.makedirs(json_dir, exist_ok=True)
    raw_path = os.path.join(raw_dir, f"{slug}.html")
    json_path = os.path.join(json_dir, f"{slug}.json")
    return raw_path, json_path


def fetch_html(url: str, timeout: int = 30) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=timeout)
    resp.raise_for_status()
    return resp.text


@app.command()
def scrape(
    url: str = typer.Argument(..., help="Kuvera scheme page URL"),
    slug: str = typer.Option(..., "--slug", help="Safe filename slug for outputs"),
    expect_name: Optional[str] = typer.Option(None, "--expect-name", help="Expected scheme name"),
    expect_nav: Optional[str] = typer.Option(None, "--expect-nav", help="Expected NAV text (as shown)"),
    expect_aum: Optional[str] = typer.Option(None, "--expect-aum", help="Expected AUM text (e.g., '2,017 Cr')"),
    expect_risk: Optional[str] = typer.Option(None, "--expect-risk", help="Expected risk text (e.g., 'Very High Risk')"),
    show_table: bool = typer.Option(True, "--show-table/--no-show-table", help="Print summary table"),
):
    console = Console()
    try:
        html = fetch_html(url)
    except Exception as e:
        print(f"[red]Failed to fetch URL:[/red] {url}\n{e}")
        raise typer.Exit(code=1)

    soup = BeautifulSoup(html, "lxml")
    record = build_record(url, html, soup)

    # Validation if provided
    expect = {
        "name": expect_name,
        "nav": expect_nav,
        "aum": expect_aum,
        "risk": expect_risk,
    }
    errs = validate_expectations(record, expect)
    if errs:
        print("[yellow]Validation mismatches:[/yellow]")
        for e in errs:
            print(f"- {e}")

    raw_path, json_path = ensure_dirs(slug)
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(html)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)

    if show_table:
        table = Table(title="Kuvera Scheme Summary")
        table.add_column("Field")
        table.add_column("Value")
        scheme = record["scheme"]
        table.add_row("Name", scheme.get("name") or "")
        table.add_row("NAV", scheme.get("nav") or "")
        table.add_row("AUM", scheme.get("aum") or "")
        table.add_row("Expense Ratio (TER)", scheme.get("expense_ratio") or "")
        table.add_row("Risk", scheme.get("risk") or "")
        table.add_row("Benchmark", scheme.get("benchmark") or "")
        other = record["other_information"]
        table.add_row("Minimum SIP", other.get("minimum_sip") or "")
        table.add_row("Minimum lumpsum", other.get("minimum_lumpsum") or "")
        table.add_row("Additional lumpsum", other.get("additional_lumpsum") or "")
        table.add_row("Portfolio turnover", other.get("portfolio_turnover") or "")
        table.add_row("Lock-in period", other.get("lock_in_period") or "")
        table.add_row("Exit load", other.get("exit_load") or "")
        console.print(table)

        print(f"\n[green]Saved raw HTML:[/green] {raw_path}")
        print(f"[green]Saved JSON:[/green] {json_path}")


if __name__ == "__main__":
    app()


