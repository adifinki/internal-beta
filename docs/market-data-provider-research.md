# Market data: alternatives to Yahoo Finance

Date: 2026-12-08. Context: market-data returns 502s when Yahoo throttles (IEMG, NBIX). PR #4 added a Redis cache in front of Yahoo and stopped caching empty answers; this doc looks at replacing or backing up Yahoo itself.

## 1. What market-data uses Yahoo for today

All Yahoo access goes through `services/market-data/src/infrastructure/yfinance_adapter.py` (the `yfinance` library, no key, unofficial).

| Use | yfinance call | Used by | Needs |
|---|---|---|---|
| Daily OHLCV + dividends + splits | `Ticker.history(period)` with periods 1d, 5d, 1mo, 1y, 5y, 10y | `/tickers/prices`, `/tickers/returns` (log returns for risk, correlation, VaR) | Up to 10y daily history, US + TASE + Europe + EM + ETFs |
| Ticker search | `yf.Search(query)` | `/tickers/search` (portfolio autocomplete) | Symbol, name, exchange, type |
| Ticker info | `Ticker.get_info()` | `/tickers/{t}/info`, quality, screener | `sector`, `industry`, market cap, `quoteType`, `category`, `fundFamily`, `forwardPE`, `trailingPegRatio`, ETF yield |
| Annual income statement | `Ticker.financials` | quality score, moat, GARP | Total Revenue, Gross Profit, Operating Income, Net Income, Tax Rate For Calcs |
| Annual balance sheet | `Ticker.balance_sheet` | quality (ROIC) | Invested Capital |
| Annual cash flow | `Ticker.cashflow` | quality | Free Cash Flow |
| Screener | info + 3 statements per ticker, in batches | `/screener/cheap-quality` over S&P 400 / S&P 500 | ~4 calls x 400-500 tickers on a cold cache |

Ticker notation: numeric TASE security numbers (e.g. `1159094`, Israeli ETFs and funds) map to `1159094.TA`; share classes `BRK.B` map to `BRK-B`. Any replacement must cover numeric TASE securities, not only TASE stock symbols.

Call volume: prices are cached in Redis (prices, returns, info and fundamentals all have TTLs since PR #4), so steady-state traffic is low. The bursts are a cold screener run (~2,000 calls) and a fresh portfolio with many new tickers.

## 2. Candidates

Figures from the vendors' pricing pages where I could read them (Twelve Data, EODHD, FMP), otherwise from recent third-party reviews; check the vendor page before paying.

| Provider | Free tier | Cheapest useful paid | History | TASE | Europe / EM / ETFs | Fundamentals (statements, sector, PE/PEG) | Search | Python | Key / account |
|---|---|---|---|---|---|---|---|---|---|
| **Yahoo (yfinance)**, today | Unofficial, no stated limit; throttles (429) | n/a | 10y+ | Yes, incl. numeric `.TA` | Yes | Yes, all fields we use | Yes | `yfinance` | None |
| **Tiingo** | $0 personal: 1,000 req/day, 50 req/hour | Power ~$30/mo | 30y+ daily, adjusted | No | US stocks + US ETFs/mutual funds, some China | Paid add-on only | Yes (US) | `tiingo` | Free account + key |
| **Financial Modeling Prep** | 250 req/day, 500 MB/30d; EOD, profiles (sector), 5y annual statements, US only | Starter $29/mo ($19 annual), 300/min, US | 5y on free, 30y paid | No (UK/Canada only on Premium+) | US ETFs; intl on higher tiers | Yes (best of the cheap ones, US) | Yes | REST, community SDKs | Free account + key |
| **Twelve Data** | Basic: 800 credits/day, 8/min; US equities + ETFs prices only, no fundamentals, internal non-display use | Grow $29/mo (fundamentals, 20+ markets); **TASE needs Pro $99/mo** | 20y+ | Pro+ (lists numeric TASE securities and ETFs) | Yes on paid | Grow+ | Yes | `twelvedata` (official) | Free account + key |
| **EODHD** | 20 calls/day, 1y history: trial only | EOD All-World £19.99/mo; Fundamentals £59.99/mo; All-in-one £99.99/mo; 100k calls/day | 30y+ | Not confirmed (Tel Aviv missing from the public exchange page I read) | Yes, 60-70 exchanges | Fundamentals plan (10 calls each) | Yes | `eodhd` (official) | Account + key, paid |
| **Alpha Vantage** | 25 req/day | ~$50/mo | 20y+ | No / patchy | Some intl symbols, ETFs | Yes (US) | Yes | `alpha_vantage` | Free account + key |
| **Massive (ex-Polygon)** | 5 req/min, ~2y history, EOD | Stocks Starter ~$29/mo | 2y free, 5-20y paid | No | US only | Limited (US filings) | Yes (US) | `massive` / `polygon-api-client` | Free account + key |
| **Finnhub** | 60 req/min, US focus; historical candles not on free | ~$50+/mo per market | 1y free | Paid intl only | Paid | Partly free (profile, basic metrics) | Yes | `finnhub-python` | Free account + key |
| **Stooq** | Free CSV, daily quota | n/a | Decades | Some | Yes | None | No | none (pandas-datareader dropped it) | **Since 2026 needs a captcha API key**; JS browser check can block scripts |

## 3. What fits

No candidate matches Yahoo on all four of: free, no account, TASE (incl. numeric funds), fundamentals. Two findings drive the recommendation:

- The throttled tickers in CF9714E2 (IEMG, NBIX) are US-listed. US daily prices are the bulk of calls and are where free keyed providers are strong.
- TASE numeric securities and the statement fields the quality score reads are only cheaply available from Yahoo. Moving them means Twelve Data Pro ($99/mo) or EODHD (TASE unconfirmed), which is too much for a small private app.

## 4. Recommendation

**Primary for daily prices: Tiingo (free personal plan). Fallback for everything else and for any Tiingo miss: Yahoo. Redis cache in front of both.**

- Tiingo: $0, 30+ years of adjusted daily history (covers our 10y), US stocks, ETFs and mutual funds, stable documented REST API, official Python client, personal use is within the terms of a small private app. 1,000 req/day and 50 req/hour are enough behind the Redis cache (one call per ticker per TTL).
- Yahoo stays for TASE / Europe / EM tickers, ticker info, statements, search and the screener, and as fallback when Tiingo errors or does not know a symbol.
- Why not FMP as primary: the free tier is tighter (250/day) and only 5y of history; it is the better pick if we later want to move **US fundamentals** off Yahoo too (Starter $19-29/mo). Add it as a second provider only if the screener keeps hitting Yahoo limits.
- If TASE must also leave Yahoo, the paid option is Twelve Data Pro ($99/mo, lists numeric TASE securities). Not recommended at this size.

### Plan once the key exists (step 3)

1. PR 1: `MarketDataProvider` protocol in `src/infrastructure/` (`fetch_prices`, `fetch_info`, `fetch_statements`, `search`), current adapter moved behind it as `YahooProvider`, no behaviour change.
2. PR 2: `TiingoProvider` for daily prices (`/tiingo/daily/{t}/prices`, mapped to the Open/High/Low/Close/Volume/Dividends/Stock Splits frame `Price.from_yfinance` expects), plus a `FallbackProvider` that tries Tiingo then Yahoo for prices. Numeric/`.TA` and other non-US symbols go straight to Yahoo. Key read from env `TIINGO_API_KEY`; provider disabled when unset, so the app keeps working without it.
3. PR 3 (infra repo): k8s secret `market-data-tiingo` with `TIINGO_API_KEY`, mounted as env on the market-data deployment.

### What the owner needs to do

Create a free Tiingo account (tiingo.com, personal plan), copy the API token, and add it to the cluster as a k8s secret (never in the repo), e.g.:

```sh
kubectl -n <namespace> create secret generic market-data-tiingo --from-literal=TIINGO_API_KEY=<token>
```

## Sources

- Twelve Data pricing and TASE page: https://twelvedata.com/pricing, https://twelvedata.com/exchanges/xtae
- EODHD pricing and limits: https://eodhd.com/pricing, https://eodhd.com/financial-apis/api-limits, https://eodhd.com/list-of-stock-markets
- FMP pricing: https://site.financialmodelingprep.com/developer/docs/pricing
- Massive rate limits: https://massive.com/knowledge-base/article/what-is-the-request-limit-for-massives-restful-apis
- Stooq API key change: https://github.com/pydata/pandas-datareader/issues/1012
- Free tier roundups (Tiingo, Alpha Vantage, Finnhub): https://dev.to/kevin_menesesgonzlez/free-stock-market-api-7-real-options-in-2026-tested-48b7, https://finks.ai/api/compare/finnhub
