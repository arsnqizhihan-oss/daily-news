# daily-news

A small RSS news fetcher, written from scratch with only the Python
standard library (urllib + xml.etree.ElementTree). No API keys needed.

## Sources

- World: BBC News, BBC World, Al Jazeera, Guardian World, France 24, DW
- Stocks: CNBC, MarketWatch, Investing.com
- Crypto: CoinDesk, Cointelegraph, Decrypt, The Block

## Output

Articles are saved as Markdown files under `news/YYYY-MM-DD/`
(Beijing date), one file per article, with YAML frontmatter
(title, source, url, date, category, lang). Deduplication is by URL,
tracked in `seen.json`.

## Schedule

GitHub Actions runs `python3 fetch_news.py` twice a day
(`30 10,22 * * *` — 18:30 and 06:30 Beijing time) and commits the
new articles back to this repo.

## Run it yourself

```sh
python3 fetch_news.py
```
