import sys
import yfinance as yf

def get_stock_data(ticker_symbol):
    stock = yf.Ticker(ticker_symbol)
    info = stock.info
    data = {
        "Ticker": ticker_symbol.upper(),
        "Current Price": info.get("currentPrice") or info.get("regularMarketPrice"),
        "P/E Ratio": info.get("trailingPE"),
        "Forward P/E": info.get("forwardPE"),
        "Market Cap": info.get("marketCap"),
        "Free Cash Flow": info.get("freeCashflow"),
        "ROE": info.get("returnOnEquity"),
    }
    print(data)

if __name__ == "__main__":
    get_stock_data(sys.argv[1])
