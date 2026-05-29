from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
import httpx
import os
from datetime import datetime

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
}

# Top tickers to scan by default
DEFAULT_TICKERS = [
    "SPY", "QQQ", "AAPL", "NVDA", "TSLA", "AMD", "META",
    "AMZN", "GOOGL", "MSFT", "PLTR", "GME", "AMC", "SOFI"
]

async def get_stocktwits_sentiment(ticker: str, client: httpx.AsyncClient):
    try:
        url = f"https://api.stocktwits.com/api/2/streams/symbol/{ticker}.json"
        resp = await client.get(url, headers=HEADERS, timeout=8)
        data = resp.json()

        messages = data.get("messages", [])
        if not messages:
            return None

        bull_count = 0
        bear_count = 0
        neutral_count = 0
        top_messages = []

        for msg in messages[:20]:
            sentiment = msg.get("entities", {}).get("sentiment", {})
            basic = sentiment.get("basic", "") if sentiment else ""
            if basic == "Bullish":
                bull_count += 1
            elif basic == "Bearish":
                bear_count += 1
            else:
                neutral_count += 1

            if len(top_messages) < 3 and msg.get("body"):
                top_messages.append(msg["body"][:120])

        total = bull_count + bear_count + neutral_count
        if total == 0:
            return None

        bull_pct = round((bull_count / total) * 100)
        bear_pct = round((bear_count / total) * 100)

        if bull_pct > 55:
            sentiment_label = "bullish"
        elif bear_pct > 55:
            sentiment_label = "bearish"
        else:
            sentiment_label = "neutral"

        return {
            "ticker": ticker,
            "sentiment": sentiment_label,
            "bull_pct": bull_pct,
            "bear_pct": bear_pct,
            "message_count": len(messages),
            "top_messages": top_messages,
            "source": "Stocktwits"
        }
    except Exception:
        return None

async def get_yahoo_news(ticker: str, client: httpx.AsyncClient):
    try:
        url = f"https://query1.finance.yahoo.com/v1/finance/search?q={ticker}&newsCount=3&quotesCount=1"
        resp = await client.get(url, headers=HEADERS, timeout=8)
        data = resp.json()

        news = data.get("news", [])
        quotes = data.get("quotes", [])

        price_info = {}
        if quotes:
            q = quotes[0]
            price_info = {
                "price": q.get("regularMarketPrice"),
                "change_pct": q.get("regularMarketChangePercent"),
                "name": q.get("longname") or q.get("shortname", ticker)
            }

        headlines = [n.get("title", "") for n in news[:3] if n.get("title")]

        return {
            "headlines": headlines,
            "price_info": price_info
        }
    except Exception:
        return {"headlines": [], "price_info": {}}

async def get_fear_greed(client: httpx.AsyncClient):
    try:
        url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
        resp = await client.get(url, headers=HEADERS, timeout=8)
        data = resp.json()
        score = data.get("fear_and_greed", {}).get("score", 50)
        rating = data.get("fear_and_greed", {}).get("rating", "Neutral")
        return {"score": round(score), "rating": rating}
    except Exception:
        return {"score": 50, "rating": "Neutral"}

@app.get("/scan")
async def scan():
    async with httpx.AsyncClient() as client:
        # Get fear & greed index
        fear_greed = await get_fear_greed(client)

        results = []
        for ticker in DEFAULT_TICKERS:
            st_data = await get_stocktwits_sentiment(ticker, client)
            yf_data = await get_yahoo_news(ticker, client)

            if st_data:
                st_data["headlines"] = yf_data.get("headlines", [])
                st_data["price_info"] = yf_data.get("price_info", {})
                results.append(st_data)

        # Sort: bearish and bullish first, then by message count
        results.sort(key=lambda x: (x["sentiment"] != "neutral", x["message_count"]), reverse=True)

        return {
            "results": results,
            "fear_greed": fear_greed,
            "scanned_at": datetime.utcnow().isoformat(),
            "tickers_scanned": len(DEFAULT_TICKERS)
        }

@app.get("/ticker/{ticker}")
async def get_ticker(ticker: str):
    ticker = ticker.upper()
    async with httpx.AsyncClient() as client:
        st_data = await get_stocktwits_sentiment(ticker, client)
        yf_data = await get_yahoo_news(ticker, client)

    if not st_data:
        st_data = {
            "ticker": ticker,
            "sentiment": "neutral",
            "bull_pct": 50,
            "bear_pct": 50,
            "message_count": 0,
            "top_messages": [],
            "source": "Stocktwits"
        }

    st_data["headlines"] = yf_data.get("headlines", [])
    st_data["price_info"] = yf_data.get("price_info", {})
    return st_data

@app.get("/health")
async def health():
    return {"status": "ok"}
