"""Fetch jobs straight from employers, so the link goes to their own application page.

Greenhouse, Lever and Ashby run the careers pages of many companies and publish each one's
open jobs as public JSON, with no key. To add an employer, find its careers page: the part of
the address after boards.greenhouse.io/, jobs.lever.co/ or jobs.ashbyhq.com/ is its token.
"""

import html
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import httpx

from life200.domain.job import JobPosting

SOURCE = "employer"
USER_AGENT = "life200-job-search"
_WORKERS = 5

# token: the employer's name, as on the sponsor register where it matters.
GREENHOUSE = {
    "adyen": "Adyen",
    "airbnb": "Airbnb",
    "akunacapital": "Akuna Capital",
    "algolia": "Algolia",
    "anthropic": "Anthropic",
    "appier": "Appier",
    "aqr": "AQR Capital Management",
    "asana": "Asana",
    "blankstreet": "Blank Street",
    "blockchain": "Blockchain.com",
    "bloomreach": "Bloomreach",
    "brandwatch": "Brandwatch",
    "celonis": "Celonis",
    "cloudflare": "Cloudflare",
    "coinbase": "Coinbase",
    "contentful": "Contentful",
    "databricks": "Databricks",
    "datadog": "Datadog",
    "dataiku": "Dataiku",
    "deliveroo": "Deliveroo",
    "dropbox": "Dropbox",
    "drweng": "DRW",
    "elastic": "Elastic",
    "elwoodtechnologies": "Elwood Technologies",
    "engineersgate": "Engineers Gate",
    "epicgames": "Epic Games",
    "fanduel": "FanDuel",
    "figma": "Figma",
    "fireblocks": "Fireblocks",
    "flowtraders": "Flow Traders",
    "form3": "Form3",
    "gitlab": "GitLab",
    "gocardless": "GoCardless",
    "graphcore": "Graphcore",
    "gymshark": "Gymshark",
    "hellofresh": "HelloFresh",
    "helsing": "Helsing",
    "imc": "IMC",
    "intercom": "Intercom",
    "isomorphiclabs": "Isomorphic Labs",
    "janestreet": "Jane Street",
    "jumptrading": "Jump Trading",
    "mangroup": "Man Group",
    "modoenergy": "Modo Energy",
    "mongodb": "MongoDB",
    "monzo": "Monzo Bank",
    "n26": "N26",
    "okta": "Okta",
    "paypay": "PayPay",
    "phaidra": "Phaidra",
    "pinterest": "Pinterest",
    "point72": "Point72",
    "polyai": "PolyAI",
    "quberesearchandtechnologies": "Qube Research & Technologies",
    "reddit": "Reddit",
    "ripple": "Ripple",
    "robinhood": "Robinhood",
    "roblox": "Roblox",
    "roku": "Roku",
    "rubrik": "Rubrik",
    "samsara": "Samsara",
    "scaleai": "Scale AI",
    "schonfeld": "Schonfeld",
    "squarepointcapital": "Squarepoint Capital",
    "squarespace": "Squarespace",
    "stabilityai": "Stability AI",
    "stripe": "Stripe",
    "tanium": "Tanium",
    "thunes": "Thunes",
    "tide": "Tide",
    "toast": "Toast",
    "towerresearchcapital": "Tower Research Capital",
    "twilio": "Twilio",
    "twitch": "Twitch",
    "typeform": "Typeform",
    "vercel": "Vercel",
    "verkada": "Verkada",
    "virtu": "Virtu Financial",
    "worldquant": "WorldQuant",
    "xendit": "Xendit",
    "zscaler": "Zscaler",
}
LEVER = {
    "belvederetrading": "Belvedere Trading",
    "farfetch": "Farfetch",
    "healx": "Healx",
    "jumpcloud": "JumpCloud",
    "ninjavan": "Ninja Van",
    "nium": "Nium",
    "palantir": "Palantir Technologies",
    "zopa": "Zopa Bank",
}
ASHBY = {
    "accurx": "Accurx",
    "airwallex": "Airwallex",
    "beamery": "Beamery",
    "clearbank": "ClearBank",
    "cohere": "Cohere",
    "deliveroo": "Deliveroo",
    "elevenlabs": "ElevenLabs",
    "elliptic": "Elliptic",
    "encord": "Encord",
    "faculty": "Faculty Science",
    "freetrade": "Freetrade",
    "hyperexponential": "hyperexponential",
    "immersivelabs": "Immersive Labs",
    "improbable": "Improbable",
    "juro": "Juro",
    "kaluza": "Kaluza",
    "keyrock": "Keyrock",
    "marshmallow": "Marshmallow",
    "miro": "Miro",
    "mollie": "Mollie",
    "moneybox": "Moneybox",
    "multiverse": "Multiverse",
    "notion": "Notion",
    "oaknorth": "OakNorth Bank",
    "openai": "OpenAI",
    "paddle": "Paddle",
    "perplexity": "Perplexity",
    "plaid": "Plaid",
    "pleo": "Pleo",
    "quantexa": "Quantexa",
    "ramp": "Ramp",
    "signal-ai": "Signal AI",
    "snyk": "Snyk",
    "speechmatics": "Speechmatics",
    "supabase": "Supabase",
    "synthesia": "Synthesia",
    "tractable": "Tractable",
    "trainline": "Trainline",
    "truelayer": "TrueLayer",
    "wayve": "Wayve Technologies",
    "zego": "Zego",
}
# Employers on the UK sponsor register under a different legal name.
LEGAL_NAMES = {
    "Blockchain.com": "Blockchain (GB) Limited",
    "DRW": "DRW Investments (UK) Ltd",
    "Deliveroo": "Roofoods Ltd",
    "Encord": "Cord Technologies Limited",
    "HelloFresh": "Grocery Delivery E-services UK Ltd",
    "Moneybox": "Digital Moneybox Limited",
    "Stripe": "Stripe Payments UK Ltd",
}
BOARDS = {"greenhouse": GREENHOUSE, "lever": LEVER, "ashby": ASHBY}
_LIST_URL = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}

# Towns that also exist elsewhere (Cambridge, Birmingham...) count only next to "UK" and so on.
_COUNTRY = {
    "gb": re.compile(
        r"\b(uk\d?|united kingdom|england|scotland|(?<!new south )wales|northern ireland|"
        r"london(?!,? (?:ontario|on|ky|oh)\b)|manchester(?!,? (?:nh|new hampshire)\b)|edinburgh|"
        r"glasgow|belfast|bristol|leeds)\b",
        re.IGNORECASE,
    ),
    "sg": re.compile(r"\bsingapore\b", re.IGNORECASE),
    "jp": re.compile(r"\b(japan|tokyo|osaka|kyoto|fukuoka)\b", re.IGNORECASE),
    "tw": re.compile(r"\b(taiwan|taipei|hsinchu|taichung|tainan|kaohsiung)\b", re.IGNORECASE),
}
_NAMES = {"gb": "UK", "sg": "Singapore", "jp": "Japan", "tw": "Taiwan"}
_TOWNS = {
    "gb": "London Manchester Edinburgh Glasgow Belfast Bristol Leeds Cambridge Oxford Birmingham "
    "Derby Cardiff Sheffield Nottingham Reading Newcastle Liverpool Brighton",
    "sg": "",
    "jp": "Tokyo Osaka Kyoto Fukuoka",
    "tw": "Taipei Hsinchu Taichung Tainan Kaohsiung",
}


class EmployerError(RuntimeError):
    pass


def countries(place: str) -> list[str]:
    """The markets we cover that a location names: 'London; Singapore' -> gb and sg."""
    return [code for code, pattern in _COUNTRY.items() if pattern.search(place)]


def tidy_place(place: str, country: str) -> str:
    """'London, Montreal, Singapore' for gb -> 'London, UK'. Only the part in that country."""
    towns = [t for t in _TOWNS[country].split() if re.search(rf"\b{t}\b", place, re.IGNORECASE)]
    if towns:
        return f"{towns[0]}, {_NAMES[country]}"
    if re.search(r"\bremote\b", place, re.IGNORECASE):
        return f"Remote, {_NAMES[country]}"
    return _NAMES[country]


def plain_text(content: str) -> str:
    """Greenhouse sends the ad as HTML that has itself been escaped."""
    text = re.sub(r"</(p|li|div|h\d|ul)>|<br\s*/?>", "\n", html.unescape(content))
    text = html.unescape(re.sub(r"<[^>]+>", "", text)).replace("\xa0", " ")
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def _date(value: Any) -> datetime | None:
    if isinstance(value, int):  # Lever: milliseconds
        return datetime.fromtimestamp(value / 1000, UTC)
    return datetime.fromisoformat(value) if value else None


def _fields(ats: str, item: dict[str, Any]) -> dict[str, Any]:
    """The same few facts from each system's own field names."""
    if ats == "greenhouse":
        return {
            "id": item["id"],
            "title": item["title"],
            "place": (item.get("location") or {}).get("name") or "",
            "url": item["absolute_url"],
            "posted": item.get("first_published") or item.get("updated_at"),
            "description": "",  # comes from the job's own address
        }
    if ats == "lever":
        where = item.get("categories") or {}
        lists = "\n".join(plain_text(x.get("content") or "") for x in item.get("lists") or [])
        return {
            "id": item["id"],
            "title": item["text"],
            "place": "; ".join(where.get("allLocations") or [where.get("location") or ""]),
            "url": item["hostedUrl"],
            "posted": item.get("createdAt"),
            "description": f"{item.get('descriptionPlain') or ''}\n{lists}".strip(),
        }
    others = [x.get("location") or "" for x in item.get("secondaryLocations") or []]
    return {
        "id": item["id"],
        "title": item["title"],
        "place": "; ".join([item.get("location") or "", *others]),
        "url": item["jobUrl"],
        "posted": item.get("publishedAt"),
        "description": item.get("descriptionPlain") or "",
    }


def _get(http: httpx.Client, url: str) -> Any:
    """One polite retry: a busy or dropped connection should not lose an employer."""
    for attempt in (1, 2):
        try:
            response = http.get(url)
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            if attempt == 2:
                raise EmployerError(type(exc).__name__) from exc
            time.sleep(2)
    raise AssertionError("unreachable")


def fetch_board(
    http: httpx.Client, ats: str, token: str, company: str, wanted: Callable[[str], bool]
) -> list[JobPosting]:
    """One employer's open jobs in our markets whose title is `wanted`, one per country."""
    data = _get(http, _LIST_URL[ats].format(token))
    items = data if isinstance(data, list) else data.get("jobs") or []
    jobs = []
    for item in items:
        if item.get("isListed") is False:  # Ashby: open only to people with the link
            continue
        job = _fields(ats, item)
        where = countries(job["place"])
        if not where or not wanted(job["title"]):
            continue
        if ats == "greenhouse":
            detail = _get(http, f"{_LIST_URL[ats].format(token)}/{job['id']}")
            job["description"] = plain_text(detail.get("content") or "")
        jobs += [
            JobPosting(
                source=SOURCE,
                source_id=f"{ats}:{token}:{job['id']}:{country}",
                country=country,
                title=job["title"].strip(),
                company=company,
                location=tidy_place(job["place"], country),
                description=job["description"],
                url=job["url"],
                posted_at=_date(job["posted"]),
                raw={
                    "ats": ats,
                    "board": token,
                    "location": job["place"],
                    "legal_name": LEGAL_NAMES.get(company),
                },
            )
            for country in where
        ]
    return jobs


def fetch_jobs(
    wanted: Callable[[str], bool], http: httpx.Client | None = None
) -> tuple[list[JobPosting], list[str]]:
    """Every employer's matching jobs, and the names of employers that could not be read."""
    client = http or httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT})
    boards = [(ats, token, name) for ats, group in BOARDS.items() for token, name in group.items()]

    def one(board: tuple[str, str, str]) -> tuple[str, list[JobPosting] | None]:
        try:
            return board[2], fetch_board(client, *board, wanted)
        except (EmployerError, KeyError, TypeError, ValueError):  # gone, or a changed format
            return board[2], None

    with ThreadPoolExecutor(_WORKERS) as pool:
        results = list(pool.map(one, boards))
    jobs = [job for _, found in results if found for job in found]
    return jobs, [name for name, found in results if found is None]
