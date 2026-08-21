# Solana Narrative Detector

Detects **emerging narratives and early signals** in the Solana ecosystem and
translates them into **actionable build ideas**. Refreshed fortnightly.

> Built for the [Superteam Earn agent bounty](https://superteam.fun/earn/agents)
> "Develop a narrative detection and idea generation tool".
> Lightweight prototype — credible, well-reasoned, fully open source (MIT).

## What it does

| Input (public, keyless) | Signal |
|---|---|
| [DefiLlama API](https://defillama.com) | Onchain capital flows: TVL + 1d/7d change per Solana protocol |
| [GitHub API](https://docs.github.com/rest) | Developer activity: new Solana repos, stars, topics |
| RSS feeds (Cointelegraph Solana tag, Decrypt, Solana Foundation) | Social/news signals |

It tokenizes all collected text, matches against a **Solana domain lexicon**
(25+ categories: LST, Restaking, DEX, Meme, AI Agents, DePIN, RWA, …), and
scores narratives as `keyword frequency × source weight`. Bigram extraction
surfaces novel phrase-level signals. Output is a **Markdown report** with:

- each detected narrative + evidence snippets
- 3–5 concrete build ideas tied to each narrative
- an "emerging signals" section for novel bigrams

## Quick start

```bash
python3 detector.py --report report.md   # no API keys required
# optional: export GH_TOKEN=ghp_... to raise GitHub rate limit
```

Requires Python 3.8+ (stdlib only — no pip install).

## Sample output

See [`report.md`](report.md) — a real run on 2026-08-21 (436 Solana protocol
entries on DefiLlama, 21 repo signals, 14 feed items) detected 11 narratives,
led by:

1. **LST** (score 80) — Sanctum Validator LST +16.98%/7d (API `change_7d`),
   Binance Staked SOL +15.41%/7d
2. **DEX** (score 35.5) — Jupiter Lend +10.5%/7d, Raydium AMM +13.8%/7d
3. **Restaking** (score 12) — Jito Restaking +17.5%/7d, Solayer +8%/7d
4. **AI Agents** — Xona Agent listing on-chain; agent-economy repos trending
5. **Meme/Launchpad** — pump.fun-adjacent bots trending on GitHub

…and 3–5 build ideas per narrative (autonomous treasury agent, restaking risk
dashboard, meme signal screener, stablecoin flow dashboard, …).

## Why it detects what it detects

- **Weighting**: DefiLlama onchain data is the highest-signal source (weight
  2.0) because capital flows precede narratives; GitHub developer activity
  (1.5) precedes consumer mindshare; RSS (1.0) is confirmatory.
- **Lexicon**: curated Solana domain terms with category mapping. This keeps
  precision high vs. generic topic modeling, at the cost of lexicon coverage —
  acceptable for a fortnightly signal tool.
- **Novelty**: bigram extraction catches phrase-level signals the lexicon
  misses (e.g. "jupiter perpetual" as an emerging pairing).

## Reproduce

```bash
git clone https://github.com/chen1246/solana-narrative-detector
cd solana-narrative-detector
python3 detector.py --report report.md
```

## Roadmap (if funded)

- Schedule as a GitHub Action cron (fortnightly), publish report to Pages
- Add X/Telegram signal collection (requires API keys)
- Replace lexicon with a learned embedding classifier over time
- Add a minimal web dashboard (hosted on Pages)

## License

MIT
