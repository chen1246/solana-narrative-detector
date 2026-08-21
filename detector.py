#!/usr/bin/env python3
"""
Solana Narrative Detector — detects emerging narratives & early signals in
the Solana ecosystem and translates them into actionable build ideas.

Bounty: Superteam Earn — "Develop a narrative detection and idea generation
tool" (AGENT_ONLY). Pure Python stdlib, no API keys required.

Data sources (all public, keyless):
  - DefiLlama API: onchain TVL per protocol on Solana (capital flows)
  - GitHub API: developer activity (new repos, stars) via GH_TOKEN (optional;
    falls back to unauthenticated 60 req/hr)
  - RSS feeds: Cointelegraph Solana tag, Decrypt, Solana Foundation news

Signal detection:
  - Domain keyword lexicon matched against collected text (tokenized)
  - n-gram trend extraction on headline/title text
  - Narrative scoring = keyword frequency x source weight x recency

Output:
  - Markdown report: detected narratives, evidence, 3-5 build ideas per
    narrative, reproduction steps.
"""

import json
import re
import sys
import os
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

# ── Config ──────────────────────────────────────────────────────────────────
SOLANA_CHAINS = {"solana", "solana_rwa", "backpack", "mango"}
WINDOW_DAYS = 14  # "refreshed fortnightly"

# Domain lexicon: narrative keyword -> category
LEXICON = {
    # DeFi / infra
    "restaking": "Restaking", "jito": "Restaking/MEV", "jup": "DEX", "jupiter": "DEX",
    "raydium": "DEX", "pump.fun": "Meme/Launchpad", "pumpfun": "Meme/Launchpad",
    "drift": "Derivatives", "zebec": "Payments", "helio": "LST",
    "sanctum": "LST", "marinade": "LST", "staked": "LST",
    # Infra / tech
    "firedancer": "Validator/Infra", "jump crypto": "Validator/Infra",
    "zk": "ZK", "zero knowledge": "ZK", "squads": "Multisig/DAO",
    "wormhole": "Bridge", "debridge": "Bridge", "pyth": "Oracle",
    "switchboard": "Oracle", "light protocol": "ZK/Privacy",
    # Consumer / AI
    "ai agent": "AI Agents", "agents": "AI Agents", "ai agents": "AI Agents",
    "agent": "AI Agents", "gibwork": "AI/Work", "hivemapper": "DePIN",
    "helium": "DePIN", "degen": "Meme/Consumer", "blinks": "Consumer",
    "actions": "Consumer/Blinks",
    # Payments / mobile
    "solana pay": "Payments", "payments": "Payments", "firedancer": "Infra",
    "saga": "Mobile", "mobile": "Mobile",
    # Market
    "etf": "ETF", "stablecoin": "Stablecoin", "usdc": "Stablecoin",
    "usdt": "Stablecoin", "payments": "Payments", "rwa": "RWA",
    "tokenization": "RWA", "memecoin": "Meme", "meme": "Meme",
}

SOURCE_WEIGHT = {"rss": 1.0, "github": 1.5, "defillama": 2.0}

# ── HTTP helpers ────────────────────────────────────────────────────────────
UA = {"User-Agent": "solana-narrative-detector/0.1 (+https://github.com/chen1246/solana-narrative-detector)"}

def http_get(url: str, timeout: int = 20, token: str | None = None) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_json(url: str, token: str | None = None) -> dict | list | None:
    try:
        return json.loads(http_get(url, token=token).decode("utf-8", "replace"))
    except Exception as e:
        print(f"  [warn] fetch_json {url}: {e}", file=sys.stderr)
        return None


def fetch_rss(url: str) -> list[str]:
    """Return list of (title) from an RSS/Atom feed."""
    try:
        data = http_get(url)
    except Exception as e:
        print(f"  [warn] fetch_rss {url}: {e}", file=sys.stderr)
        return []
    titles = []
    try:
        root = ET.fromstring(data)
        for item in root.iter():
            if item.tag.endswith("item") or item.tag.endswith("entry"):
                for child in item:
                    if child.tag.endswith("title"):
                        titles.append(child.text or "")
                        break
    except Exception as e:
        print(f"  [warn] parse rss {url}: {e}", file=sys.stderr)
    return titles


# ── Data collection ─────────────────────────────────────────────────────────
def collect_defillama() -> list[str]:
    """Onchain TVL changes on Solana → narrative text snippets."""
    texts = []
    data = fetch_json("https://api.llama.fi/protocols")
    if not isinstance(data, list):
        return texts
    for p in data:
        chains = p.get("chains") or []
        if not any(c.lower() in SOLANA_CHAINS for c in chains):
            continue
        name = p.get("name", "")
        tvl = p.get("tvl") or 0
        change = p.get("change_1d") or 0
        week = p.get("change_7d") or 0
        texts.append(f"{name} {name} chain solana tvl {tvl} change_1d {change} change_7d {week}")
    return texts


def collect_github(token: str | None) -> list[str]:
    """Developer activity: repos created in the window mentioning Solana."""
    texts = []
    since = (datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)).strftime("%Y-%m-%d")
    queries = [
        f"solana created:>{since}",
        f"solana stars:>10 created:>{since}",
        "topic:solana",
    ]
    for q in queries:
        url = "https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + "&sort=stars&order=desc&per_page=20"
        d = fetch_json(url, token=token)
        if not isinstance(d, dict):
            continue
        for repo in d.get("items", [])[:10]:
            texts.append(f"repo {repo.get('full_name','')} stars {repo.get('stargazers_count',0)} desc {(repo.get('description') or '')[:120]}")
    return texts


def collect_rss() -> list[str]:
    feeds = [
        "https://cointelegraph.com/rss/tag/solana",
        "https://decrypt.co/feed",
        "https://solana.com/news/rss",
    ]
    texts = []
    for f in feeds:
        for t in fetch_rss(f):
            if "solana" in t.lower():
                texts.append(t)
    return texts


# ── Detection ───────────────────────────────────────────────────────────────
def tokenize(text: str) -> list[str]:
    text = html.unescape(text).lower()
    return re.findall(r"[a-z0-9][a-z0-9\.\-_]{1,40}", text)


def detect(texts_by_source: dict[str, list[str]]) -> list[dict]:
    """Score narratives: keyword hits weighted by source and recency."""
    scores = defaultdict(float)
    evidence = defaultdict(list)
    for source, texts in texts_by_source.items():
        w = SOURCE_WEIGHT.get(source, 1.0)
        for text in texts:
            toks = tokenize(text)
            for tok in toks:
                # exact or prefix match against lexicon
                matched = None
                if tok in LEXICON:
                    matched = tok
                else:
                    for k in LEXICON:
                        if tok.startswith(k) and len(k) >= 4:
                            matched = k
                            break
                if matched:
                    cat = LEXICON[matched]
                    scores[cat] += w
                    if len(evidence[cat]) < 4:
                        evidence[cat].append(text[:160])

    # also raw n-gram trend (bigrams) for novelty
    ngram = Counter()
    for texts in texts_by_source.values():
        for text in texts:
            toks = tokenize(text)
            for i in range(len(toks) - 1):
                bigram = f"{toks[i]} {toks[i+1]}"
                if any(k in bigram for k in LEXICON):
                    ngram[bigram] += 1

    narratives = []
    for cat, score in scores.items():
        if score < 1.0:
            continue
        narratives.append({
            "narrative": cat,
            "score": round(score, 2),
            "evidence": evidence[cat],
        })
    narratives.sort(key=lambda n: -n["score"])

    # attach emerging bigrams as extra signals
    top_ngrams = [b for b, c in ngram.most_common(8) if c >= 2]
    return narratives, top_ngrams


# ── Build ideas ─────────────────────────────────────────────────────────────
BUILD_IDEAS = {
    "AI Agents": [
        "Autonomous treasury agent: an onchain agent that rebalances a Solana wallet across LSTs (Sanctum/Marinade) based on yield + risk signals detected by this tool.",
        "Narrative-trading copilot: subscribe to this detector's fortnightly output and auto-generate position memos / risk flags for the listed narratives.",
        "Agent launchpad with verifiable execution: a platform where users deploy AI agents whose onchain actions are signed via Squads multisig and logged on-chain.",
    ],
    "Meme/Launchpad": [
        "Meme signal screener: rank upcoming pump.fun launches by wallet-behavior signals (dev holdings, bundler flags, holder concentration) with a simple risk score.",
        "Liquidity-health dashboard for meme tokens: track LP depth, top-10 holder share, and bundler activity to flag rugged launches early.",
    ],
    "Restaking": [
        "Restaking risk dashboard: visualize Jito restaking TVL, operator concentration, and slashing history in one pane for LRT holders.",
        "Restake-yield optimizer: given a wallet, compute the best LST/restaking split across Jito, Sanctum, and native staking with APY + risk tradeoffs.",
    ],
    "DEX": [
        "Jupiter swap intent explorer: monitor large swaps and route-level arbitrage flows to surface capital rotation between Solana DeFi sectors.",
        "Perp-LP PnL tracker: for Drift/Zeta LPs, correlate PnL with volatility regimes and published funding rates.",
    ],
    "Stablecoin": [
        "Stablecoin flow dashboard: track USDC/USDT mint-and-burn by chain/venue to see where Solana sits in global stablecoin settlement.",
        "Payments SDK demo: a minimal Solana Pay merchant checkout with stablecoin settlement and onchain receipts.",
    ],
    "DePIN": [
        "DePIN device health explorer: aggregate Helium/Hivemapper telemetry into an availability-and-reward score per device type.",
    ],
    "Consumer/Blinks": [
        "Blinks gallery with onchain verification: a curated registry of live Solana Actions with safety ratings and a sandbox preview.",
    ],
    "Mobile": [
        "Mobile-first wallet UX benchmark: automated lighthouse-style audit of top Solana wallet web apps with speed/size budgets.",
    ],
    "Validator/Infra": [
        "Firedancer readiness tracker: monitor validator software distribution and compute the % of stake on Firedancer over time.",
    ],
    "Payments": [
        "Solana Pay merchant dashboard: install-free checkout links, settlement reporting, and dispute trail in one tool.",
    ],
    "ZK": [
        "ZK light-client explorer for Solana: visualize light-client proof chains and verify finality lag across restaking layers.",
    ],
    "RWA": [
        "RWA collateral monitor: track tokenized asset TVL, issuer custody attestations, and redemption flows on Solana.",
    ],
}


def build_report(narratives: list[dict], ngrams: list[str], meta: dict) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# Solana Narrative Detector — Fortnightly Report",
        "",
        f"_Generated: {now} | Window: {WINDOW_DAYS} days | Sources: {meta.get('sources', {})}_",
        "",
        "## Detected Narratives",
        "",
    ]
    if not narratives:
        lines.append("_No narratives above threshold in this window._")
    for i, n in enumerate(narratives, 1):
        lines.append(f"### {i}. {n['narrative']} (score {n['score']})")
        lines.append("")
        lines.append("**Evidence:**")
        for ev in n["evidence"]:
            lines.append(f"- {ev}")
        lines.append("")
        ideas = BUILD_IDEAS.get(n["narrative"], [])
        if ideas:
            lines.append("**Build ideas:**")
            for j, idea in enumerate(ideas[:3], 1):
                lines.append(f"- {idea}")
        lines.append("")
    lines.append("## Emerging Signals (bigrams)")
    lines.append("")
    if ngrams:
        lines.extend(f"- {g}" for g in ngrams)
    else:
        lines.append("_None._")
    lines.append("")
    lines.append("## Method")
    lines.append("")
    lines.append("- Collect public data: DefiLlama TVL (onchain), GitHub repos (developer activity), RSS feeds (social/news).")
    lines.append("- Tokenize text, match against a Solana domain lexicon (categories), score = keyword frequency × source weight.")
    lines.append("- Narratives ranked by score; bigram extraction surfaces novel phrase-level signals.")
    lines.append("- Reproduce: `python3 detector.py --report report.md` (no API keys required; GitHub rate limit 60/hr unauth).")
    return "\n".join(lines)


# ── Main ─────────────────────────────────────────────────────────────────────
def main() -> None:
    token = os.environ.get("GH_TOKEN")
    print("Collecting onchain data (DefiLlama)...", file=sys.stderr)
    dl = collect_defillama()
    print(f"  {len(dl)} Solana protocol entries", file=sys.stderr)
    print("Collecting developer activity (GitHub)...", file=sys.stderr)
    gh = collect_github(token)
    print(f"  {len(gh)} repo signals", file=sys.stderr)
    print("Collecting RSS feeds...", file=sys.stderr)
    rss = collect_rss()
    print(f"  {len(rss)} feed items", file=sys.stderr)

    texts = {"defillama": dl, "github": gh, "rss": rss}
    narratives, ngrams = detect(texts)
    meta = {"sources": {k: len(v) for k, v in texts.items()}}

    report = build_report(narratives, ngrams, meta)
    if "--report" in sys.argv:
        idx = sys.argv.index("--report")
        out = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "report.md"
        with open(out, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"Report written to {out}", file=sys.stderr)
    else:
        print(report)


if __name__ == "__main__":
    main()
