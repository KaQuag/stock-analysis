#!/usr/bin/env python3
"""
Tải giá lịch sử từ SSI FastConnect Data và lưu thành data/<MÃ>.json cho trang web.

Chạy tự động bằng GitHub Actions (xem .github/workflows/update-ssi-data.yml)
hoặc chạy trên máy của bạn:

    SSI_CONSUMER_ID=... SSI_CONSUMER_SECRET=... python scripts/fetch_ssi.py
    # hoặc tạo file .env (KHÔNG commit) chứa hai dòng trên rồi:
    python scripts/fetch_ssi.py
    python scripts/fetch_ssi.py FPT VNM        # chỉ cập nhật vài mã

Chỉ dùng thư viện chuẩn của Python 3.8+, không cần cài thêm gì.

Biến môi trường tùy chọn:
    FULL_REFRESH=true   tải lại toàn bộ lịch sử (nên chạy định kỳ vì giá điều chỉnh thay đổi khi có chia cổ tức/tách cổ phiếu)
    HISTORY_YEARS=6     số năm lịch sử khi tải lần đầu
    ADJUSTED=true       dùng giá điều chỉnh (ClosePriceAdjusted) cho cổ phiếu
    CHUNK_DAYS=365      độ dài mỗi lần gọi API; tự giảm nếu API từ chối khoảng ngày dài
    SSI_PAUSE=1.1       số giây nghỉ giữa các lần gọi (tránh giới hạn tần suất)
    SSI_BASE_URL        mặc định https://fc-data.ssi.com.vn/api/v2/Market
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent          # thư mục chứa index.html
DATA = Path(os.environ.get("DATA_DIR", SITE / "data"))
TICKERS_FILE = SITE / "tickers.txt"
INDEXES = {"VNINDEX", "VN30", "VN100", "VNMIDCAP", "VNSMALLCAP", "VNALLSHARE",
           "HNXINDEX", "HNX30", "UPCOMINDEX", "HNXUPCOMINDEX"}
BENCHMARK = os.environ.get("BENCHMARK", "VNINDEX")


def load_dotenv():
    for p in (SITE / ".env", Path.cwd() / ".env"):
        if p.is_file():
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_dotenv()
BASE = os.environ.get("SSI_BASE_URL", "https://fc-data.ssi.com.vn/api/v2/Market").rstrip("/")
PAUSE = float(os.environ.get("SSI_PAUSE", "1.1"))
YEARS = int(os.environ.get("HISTORY_YEARS", "6"))
FULL = os.environ.get("FULL_REFRESH", "").lower() in ("1", "true", "yes")
ADJUSTED = os.environ.get("ADJUSTED", "true").lower() in ("1", "true", "yes")
CHUNK_MIN = 28
_chunk = {"days": int(os.environ.get("CHUNK_DAYS", "365"))}   # ghi nhớ độ dài khoảng mà API chấp nhận


class ApiError(Exception):
    pass


# ----------------------------------------------------------------- HTTP
def http(method, url, body=None, token=None):
    headers = {"Accept": "application/json", "Content-Type": "application/json",
               "User-Agent": "stock-analysis-site/1.0"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    last = None
    for attempt in range(5):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except urllib.error.HTTPError as e:
            text = e.read()[:300].decode("utf-8", "replace")
            if e.code == 429 or e.code >= 500:
                last = f"HTTP {e.code}: {text}"
                time.sleep(3 * (attempt + 1))
                continue
            raise ApiError(f"HTTP {e.code}: {text}")
        except (urllib.error.URLError, TimeoutError) as e:
            last = str(e)
            time.sleep(3 * (attempt + 1))
    raise ApiError(f"Không kết nối được tới {url.split('?')[0]} ({last})")


def get_token():
    cid = os.environ.get("SSI_CONSUMER_ID")
    sec = os.environ.get("SSI_CONSUMER_SECRET")
    if not cid or not sec:
        sys.exit("Thiếu SSI_CONSUMER_ID / SSI_CONSUMER_SECRET (đặt trong GitHub Secrets hoặc file .env).")
    j = http("POST", BASE + "/AccessToken", {"consumerID": cid, "consumerSecret": sec})
    if str(j.get("status")) != "200" or not (j.get("data") or {}).get("accessToken"):
        sys.exit(f"Lấy access token thất bại: {j.get('message')}")
    return j["data"]["accessToken"]


# ----------------------------------------------------------------- parsing
def field(row, *names):
    low = {k.lower(): v for k, v in row.items()}
    for n in names:
        v = low.get(n.lower())
        if v not in (None, ""):
            return v
    return None


def num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(" ", "")
    if s in ("", "-", "null"):
        return None
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", s) else s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def iso_date(v):
    s = str(v or "").strip()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", s)
    return m[0] if m else None


def ddmmyyyy(d):
    return d.strftime("%d/%m/%Y")


# ----------------------------------------------------------------- fetching
def fetch_pages(endpoint, params, token):
    out = []
    for page in range(1, 11):
        q = dict(params, pageIndex=page, pageSize=1000)
        j = http("GET", f"{BASE}/{endpoint}?{urllib.parse.urlencode(q)}", token=token)
        if str(j.get("status")) != "200":
            raise ApiError(str(j.get("message") or j))
        rows = j.get("data") or []
        out.extend(rows)
        total = j.get("totalRecord")
        if len(rows) < 1000 or (total is not None and len(out) >= int(total)):
            break
        time.sleep(PAUSE)
    return out


def fetch_range(endpoint, params_fn, start, end, token, label):
    """Gọi API theo từng khoảng ngày; tự thu nhỏ khoảng nếu API từ chối."""
    chunk = _chunk["days"]
    rows, cur = [], start
    while cur <= end:
        to = min(end, cur + dt.timedelta(days=chunk - 1))
        try:
            rows.extend(fetch_pages(endpoint, params_fn(cur, to), token))
        except ApiError as e:
            if chunk > CHUNK_MIN:
                chunk = max(CHUNK_MIN, chunk // 2)
                _chunk["days"] = chunk
                print(f"   {label}: API từ chối ({e}); thử lại với khoảng {chunk} ngày")
                time.sleep(PAUSE)
                continue
            raise
        cur = to + dt.timedelta(days=1)
        time.sleep(PAUSE)
    return rows


def stock_rows(sym, start, end, token):
    try:
        raw = fetch_range("DailyStockPrice",
                          lambda a, b: {"Symbol": sym, "fromDate": ddmmyyyy(a), "toDate": ddmmyyyy(b)},
                          start, end, token, sym)
    except ApiError as e:
        print(f"   {sym}: DailyStockPrice lỗi ({e}); chuyển sang DailyOhlc")
        raw = []
    out = []
    for r in raw:
        if str(field(r, "Symbol") or sym).upper() != sym:
            continue
        d = iso_date(field(r, "TradingDate", "Tradingdate"))
        o, h, l, c = (num(field(r, k)) for k in ("OpenPrice", "HighestPrice", "LowestPrice", "ClosePrice"))
        v = num(field(r, "TotalMatchVol", "Totalmatchvol", "TotalTradedVol", "Totaltradedvol")) or 0
        if not d or not c:
            continue
        f = 1.0
        adj = num(field(r, "ClosePriceAdjusted", "Closepriceadjusted"))
        if ADJUSTED and adj and adj > 0:
            f = adj / c
        o = o or c
        h = h or max(o, c)
        l = l or min(o, c)
        out.append([d, round(o * f, 2), round(max(h, o, c) * f, 2), round(min(l, o, c) * f, 2), round(c * f, 2), int(v)])
    if out:
        return out, ADJUSTED
    # Dự phòng: DailyOhlc (giá chưa điều chỉnh)
    return ohlc_rows(sym, start, end, token), False


def ohlc_rows(sym, start, end, token):
    raw = fetch_range("DailyOhlc",
                      lambda a, b: {"symbol": sym, "fromDate": ddmmyyyy(a), "toDate": ddmmyyyy(b), "ascending": "true"},
                      start, end, token, sym)
    out = []
    for r in raw:
        d = iso_date(field(r, "TradingDate"))
        o, h, l, c = (num(field(r, k)) for k in ("Open", "High", "Low", "Close"))
        v = num(field(r, "Volume")) or 0
        if d and c:
            o = o or c
            out.append([d, round(o, 2), round(max(h or c, o, c), 2), round(min(l or c, o, c), 2), round(c, 2), int(v)])
    return out


def index_rows(sym, start, end, token):
    try:
        out = ohlc_rows(sym, start, end, token)
    except ApiError as e:
        print(f"   {sym}: DailyOhlc lỗi ({e}); chuyển sang DailyIndex")
        out = []
    if out:
        return out
    raw = fetch_range("DailyIndex",
                      lambda a, b: {"indexId": sym, "fromDate": ddmmyyyy(a), "toDate": ddmmyyyy(b), "ascending": "true"},
                      start, end, token, sym)
    out = []
    for r in raw:
        d = iso_date(field(r, "TradingDate", "Trading Date"))
        c = num(field(r, "IndexValue"))
        v = num(field(r, "TotalMatchVol", "Totalmatchvol", "TotalVol", "Totalvol")) or 0
        if d and c:
            c = round(c, 2)
            out.append([d, c, c, c, c, int(v)])
    return out


# ----------------------------------------------------------------- main
def read_tickers(argv):
    if argv:
        syms = argv
    elif TICKERS_FILE.is_file():
        syms = [l.split("#")[0].strip() for l in TICKERS_FILE.read_text(encoding="utf-8").splitlines()]
    else:
        syms = ["FPT"]
    syms = [re.sub(r"[^A-Z0-9]", "", s.upper()) for s in syms]
    syms = [s for s in syms if s]
    if BENCHMARK not in syms:
        syms.append(BENCHMARK)
    return list(dict.fromkeys(syms))


def update(sym, token, today):
    path = DATA / f"{sym}.json"
    old = []
    if path.is_file() and not FULL:
        try:
            old = json.loads(path.read_text(encoding="utf-8")).get("rows", [])
        except (ValueError, OSError):
            old = []
    if old:
        start = dt.date.fromisoformat(old[-1][0]) - dt.timedelta(days=10)
    else:
        start = today - dt.timedelta(days=int(365.25 * YEARS))
    if sym in INDEXES:
        new, adjusted = index_rows(sym, start, today, token), False
    else:
        new, adjusted = stock_rows(sym, start, today, token)
    merged = {r[0]: r for r in old}
    merged.update({r[0]: r for r in new})
    rows = [merged[k] for k in sorted(merged)]
    if not rows:
        raise ApiError("API không trả về dữ liệu")
    doc = {
        "symbol": sym,
        "type": "index" if sym in INDEXES else "stock",
        "source": "SSI FastConnect Data",
        "unit": "point" if sym in INDEXES else "dong",
        "adjusted": adjusted,
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "fields": ["date", "open", "high", "low", "close", "volume"],
        "rows": rows,
    }
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(new), len(rows)


def main():
    syms = read_tickers(sys.argv[1:])
    DATA.mkdir(parents=True, exist_ok=True)
    token = get_token()
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=7)).date()
    print(f"Cập nhật {len(syms)} mã {'(tải lại toàn bộ)' if FULL else ''} → {DATA}")
    failed = []
    for i, sym in enumerate(syms, 1):
        try:
            got, total = update(sym, token, today)
            print(f"[{i}/{len(syms)}] {sym}: +{got} dòng mới, tổng {total} phiên")
        except ApiError as e:
            print(f"[{i}/{len(syms)}] {sym}: LỖI – {e}")
            failed.append(sym)
            if "401" in str(e) or "token" in str(e).lower():
                token = get_token()
    have = sorted(p.stem for p in DATA.glob("*.json") if p.stem != "index")
    manifest = {
        "source": "SSI FastConnect Data",
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "benchmark": BENCHMARK if (DATA / f"{BENCHMARK}.json").is_file() else None,
        "tickers": [s for s in have if s not in INDEXES],
        "indexes": [s for s in have if s in INDEXES],
    }
    (DATA / "index.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    if failed:
        print("Các mã lỗi:", ", ".join(failed))
        if len(failed) == len(syms):
            sys.exit(1)


if __name__ == "__main__":
    main()
