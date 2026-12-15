# Phân Tích Cổ Phiếu

Công cụ phân tích cổ phiếu chạy hoàn toàn trên trình duyệt, đăng bằng **GitHub Pages**, lấy giá thật từ **SSI FastConnect Data**.

## Tính năng

| Phần | Nội dung |
|---|---|
| **Tổng quan** | Giá, biến động phiên, cao/thấp 52 tuần, khối lượng, hiệu suất 1T–3N, nhận định tự động, biểu đồ nến + SMA 20/50/200 + Bollinger + khối lượng |
| **Phân tích kỹ thuật** | RSI, MACD, Stochastic (đồng bộ thời gian với biểu đồ giá), bảng tín hiệu, thước đo tổng hợp, pivot hỗ trợ/kháng cự, ATR & gợi ý cắt lỗ |
| **Rủi ro & Lợi nhuận** | CAGR, độ biến động, Sharpe, Sortino, Calmar, Max Drawdown, VaR/CVaR 95%, skewness, kurtosis, Beta, Alpha, R², tracking error; hiệu suất so với VNINDEX, drawdown, phân phối lợi suất, lợi suất theo tháng |
| **Phân tích cơ bản** | Nhập BCTC 5 năm → tăng trưởng, biên lợi nhuận, ROE/ROA, DuPont, thanh khoản, cơ cấu vốn, EPS/BVPS/FCF; phân tích ngang (YoY, năm gốc) và dọc; lưu theo mã, xuất/nhập CSV |
| **Định giá** | P/E & P/B mục tiêu, số Graham, DCF 5 năm, mô hình cổ tức Gordon, bảng độ nhạy WACC × g, P/E, P/B, P/S, EV/EBIT, lợi suất cổ tức/FCF |

## Cấu trúc

```
index.html                              trang web (một file duy nhất)
tickers.txt                             danh sách mã cần tải từ SSI
scripts/fetch_ssi.py                    script tải giá từ SSI → data/*.json
.github/workflows/update-ssi-data.yml   GitHub Action chạy script sau mỗi phiên
data/                                   (tự sinh) giá lịch sử dạng JSON
.gitignore                              chặn file .env chứa khóa
```

## Vì sao không gọi SSI trực tiếp từ trang web?

GitHub Pages là trang **công khai**: mọi thứ trong `index.html` ai cũng xem được, nên nếu đặt `ConsumerSecret` vào đó thì khóa sẽ bị lộ. Vì vậy:

1. Khóa SSI được cất trong **GitHub Secrets** (chỉ Action đọc được, không ai xem lại được kể cả bạn).
2. **GitHub Action** chạy lúc 16:20 các ngày thứ 2–6, gọi SSI, lưu giá vào `data/` rồi commit.
3. Trang web chỉ đọc file trong `data/` — cùng tên miền nên không vướng CORS, tải nhanh.

## Cài đặt từng bước

### 1. Đưa file lên repo
Tạo repo mới (ví dụ `stock-analysis`, chọn *Public*) → *Add file → Upload files* → kéo vào `index.html`, `tickers.txt`, `README.md`, `.gitignore` và thư mục `scripts` → *Commit changes*.

> Thư mục bắt đầu bằng dấu chấm (`.github`) thường bị ẩn khi kéo thả. Cách chắc chắn: *Add file → Create new file*, gõ tên `.github/workflows/update-ssi-data.yml`, dán nội dung file đó vào → *Commit*.

### 2. Thêm khóa SSI vào Secrets
*Settings → Secrets and variables → Actions → New repository secret*, tạo 2 secret:

| Name | Value |
|---|---|
| `SSI_CONSUMER_ID` | ConsumerID của bạn (tạo trên iBoard SSI) |
| `SSI_CONSUMER_SECRET` | ConsumerSecret của bạn |

### 3. Chạy lần đầu
Tab *Actions* → chọn **Cập nhật dữ liệu SSI** → *Run workflow*. Lần đầu tải 6 năm lịch sử nên mất vài phút. Sau đó mỗi ngày chỉ tải các phiên mới; Chủ nhật tải lại toàn bộ để cập nhật giá điều chỉnh.

Nếu bước *Lưu dữ liệu vào repo* báo lỗi quyền: *Settings → Actions → General → Workflow permissions* → chọn **Read and write permissions**.

### 4. Bật GitHub Pages
*Settings → Pages → Source: Deploy from a branch* → `main`, thư mục `/ (root)` → *Save*. Trang có tại `https://<tài-khoản>.github.io/stock-analysis/` (mở thẳng một mã: `.../?ma=VNM`).

### Thêm/bớt mã
Sửa `tickers.txt` (mỗi dòng một mã), commit, rồi *Run workflow* (có thể nhập riêng vài mã vào ô *tickers* để chạy nhanh). VNINDEX luôn được tải để tính Beta/Alpha.

### Đặt trang trong thư mục con của repo sẵn có
Ví dụ repo `finacc` muốn trang ở `finacc/stock/`:
- Đặt `index.html`, `tickers.txt`, `scripts/` vào thư mục `stock/`.
- File workflow vẫn phải ở **gốc repo**: `.github/workflows/update-ssi-data.yml`.
- Trong file workflow đổi `SITE_DIR: .` thành `SITE_DIR: stock`.

## Chạy script trên máy của bạn (tùy chọn)

Dùng khi muốn kiểm tra khóa, hoặc nếu SSI không cho máy chủ GitHub (đặt ở nước ngoài) truy cập:

```bash
# tạo file .env (đã nằm trong .gitignore, KHÔNG commit)
echo "SSI_CONSUMER_ID=xxxx"     >  .env
echo "SSI_CONSUMER_SECRET=yyyy" >> .env

python scripts/fetch_ssi.py            # tất cả mã trong tickers.txt
python scripts/fetch_ssi.py FPT VNM    # chỉ vài mã
FULL_REFRESH=true python scripts/fetch_ssi.py   # tải lại toàn bộ
```
Rồi commit thư mục `data/` lên GitHub. Script chỉ cần Python 3.8+, không cài thêm thư viện.

## Chi tiết dữ liệu

- Cổ phiếu: API `DailyStockPrice` (giá mở/cao/thấp/đóng + `ClosePriceAdjusted`). Mặc định toàn bộ nến được nhân hệ số điều chỉnh để lợi suất không bị “gãy” khi chia cổ tức bằng cổ phiếu/tách cổ phiếu (tắt bằng `ADJUSTED=false`). Nếu API này lỗi, script dùng `DailyOhlc` (giá chưa điều chỉnh).
- Chỉ số: `DailyOhlc`, dự phòng `DailyIndex`.
- Script tự chia nhỏ khoảng ngày nếu API từ chối khoảng dài, tự thử lại khi gặp lỗi mạng/giới hạn tần suất.
- Trang hiển thị giá theo **nghìn đồng**.

## Nguồn dữ liệu khác trong trang

- **Trực tuyến (VNDirect):** thử lấy từ API biểu đồ công khai của VNDirect; có thể bị chặn (CORS).
- **CSV:** nút *Nhập CSV giá* nhận file từ CafeF / Vietstock / Investing.com (tiêu đề tiếng Việt hoặc Anh, ngày `dd/mm/yyyy` hoặc `yyyy-mm-dd`).
- **Mô phỏng:** chuỗi giá ngẫu nhiên để thử tính năng — **không phải giá thật**, biểu đồ có dấu “DỮ LIỆU MÔ PHỎNG”.

## Lưu ý

- Repo public nghĩa là file `data/*.json` cũng công khai. Hãy xem điều khoản sử dụng FastConnect Data của SSI về việc chia sẻ lại dữ liệu.
- Phục vụ học tập và nghiên cứu. Tín hiệu và giá trị định giá được tính tự động theo công thức, không phải khuyến nghị đầu tư.

Thư viện: [TradingView Lightweight Charts](https://github.com/tradingview/lightweight-charts) 4.2, [Chart.js](https://www.chartjs.org/) 4.4 (CDN jsDelivr).
