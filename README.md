# LMS HCMUT → Zalo Watcher

Công cụ tự động theo dõi **LMS HCMUT** (`lms.hcmut.edu.vn`) và gửi thông báo về **Zalo** qua Zalo Bot Platform.

## Tính năng

- Theo dõi các môn đang học (`inprogress`) trên LMS HCMUT (lọc qua `COURSES`, khớp từng phần tách bởi dấu `_` trong shortname như `CO2003`, `LCN`, `AA`, `SA`).
- Báo tin nhắn Zalo ngay khi có:
  - Học liệu mới (`🆕`) hoặc **Quiz mới** (`🔴 QUIZ MỚI`).
  - Mục đang bị khoá vừa mở truy cập (`🔓 ĐÃ MỞ` / `🔴 QUIZ ĐÃ MỞ`; mục khoá cho nhóm khác sẽ không bao giờ báo).
  - Giảng viên sửa phần chữ ở đầu tuần/mục học (`📝`).
  - Thông báo mới từ giảng viên (`📢`).
  - Tin nhắn riêng mới (`✉️`).
  - Popup notification trên LMS (`🔔`, tự lọc trùng với thông báo/học liệu cùng lượt).
  - Nhắc hạn nộp bài / sự kiện sắp tới trước **24 giờ** và **2 giờ** (`⏰`, giờ Việt Nam UTC+7).
- Tự gắn tiền tố `❗` cho các tin có từ khóa quan trọng (`thi`, `kiểm tra`, `giữa kỳ`, `cuối kỳ`, `điểm danh`, `đổi phòng`, `hoãn`, `nghỉ`, `quiz`, `deadline`, ...).
- Lần chạy đầu chỉ gửi 1 tin xác nhận (`✅ Bắt đầu theo dõi N môn trên LMS.`), không spam lịch sử cũ; môn mới thêm sau đó cũng được hấp thụ im lặng (không xả lại lịch sử cũ).
- Nếu đăng nhập LMS lỗi **3 lần liên tiếp**, gửi 1 tin cảnh báo về Zalo.

---

## 1. Tạo Zalo Bot và lấy `ZALO_BOT_TOKEN`

1. Truy cập cổng **Zalo Bot Platform**: <https://bot.zaloplatforms.com/> (hoặc <https://bot.zapps.me/>) và đăng nhập bằng tài khoản Zalo của bạn.
2. Chọn tạo Bot mới, đặt tên cho bot (ví dụ: `LMS Watcher`).
3. Sau khi tạo xong, sao chép **Bot Token** (`ZALO_BOT_TOKEN`).
4. **Lưu ý:** Không cấu hình Webhook cho bot này nếu muốn dùng lệnh lấy `chat_id` bên dưới (vì `getUpdates` và Webhook không chạy cùng lúc).

---

## 2. Lấy `ZALO_CHAT_ID`

1. Mở ứng dụng Zalo, tìm bot bạn vừa tạo và **nhắn cho bot một tin bất kỳ** (ví dụ: `hi`).
2. Chạy lệnh sau trong terminal (thay `<BOT_TOKEN>` bằng token ở bước 1):

```powershell
python -m lms_watch.zalo <BOT_TOKEN>
```

Lệnh sẽ in ra `chat_id` của bạn (chuỗi ký tự, ví dụ `1a2b3c4d5e6f7a8b9c0d`). Lưu lại để điền vào `ZALO_CHAT_ID`.

---

## 2b. (Tuỳ chọn) Dùng Telegram thay Zalo

Khi Zalo lỗi, có thể nhận tin qua Telegram. Nếu `TELEGRAM_BOT_TOKEN` có giá trị thì tool gửi qua Telegram và **bỏ qua Zalo**.

1. Mở Telegram, chat với **@BotFather**, gõ `/newbot`, đặt tên → nhận **token** (`TELEGRAM_BOT_TOKEN`).
2. Mở bot vừa tạo, bấm **Start** và gửi 1 tin bất kỳ.
3. Lấy `chat_id`:
   ```bash
   python -m lms_watch.telegram <TELEGRAM_BOT_TOKEN>
   ```
4. Điền `TELEGRAM_BOT_TOKEN` và `TELEGRAM_CHAT_ID` vào `.env` (hoặc thêm 2 secrets cùng tên trên GitHub). Muốn quay lại Zalo thì xoá `TELEGRAM_BOT_TOKEN`.

## 3. Chạy thử trên máy (Local)

Yêu cầu **Python 3.11+**.

1. Cài thư viện (chỉ cần `requests`):

```powershell
pip install -r requirements.txt
```

*(Nếu dùng Python từ Microsoft Store và lệnh `pip` báo lỗi, dùng `python -m pip install -r requirements.txt`.)*

2. Tạo file `.env` từ file mẫu:

```powershell
Copy-Item .env.example .env
```

Mở `.env` và điền đủ 4 giá trị:

```dotenv
LMS_USER=ten_dang_nhap_hcmut
LMS_PASS=mat_khau_hcmut
ZALO_BOT_TOKEN=token_cua_bot
ZALO_CHAT_ID=chat_id_cua_ban
```

3. Chạy thử ở chế độ `--dry-run` (chỉ in tin nhắn ra màn hình, **không** gửi Zalo và **không** ghi `state.json`):

```powershell
python -m lms_watch.main --dry-run
```

4. Khi thấy kết quả ổn, chạy thật để gửi tin đầu tiên và tạo `state.json`:

```powershell
python -m lms_watch.main
```

---

## 4. Triển khai tự động trên GitHub Actions

> **Quan trọng:** repo của bạn phải để **PRIVATE**, vì workflow commit `state.json` (chứa tên môn và ID trên LMS của bạn). Đừng bấm **Fork** (fork của repo public cũng là public). Không bao giờ commit file `.env`.

1. Tạo bản riêng: vào <https://github.com/new/import>, dán link repo này, chọn **Private** → Begin import.
2. Repo của bạn → **Settings** → **Secrets and variables** → **Actions**:
   - Tab **Secrets** → **New repository secret**, thêm: `LMS_USER`, `LMS_PASS`, và (`TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`) hoặc (`ZALO_BOT_TOKEN` + `ZALO_CHAT_ID`). `LMS_TOKEN` tuỳ chọn.
   - Tab **Variables** → **New repository variable** `COURSES` = mã môn của bạn, cách nhau dấu phẩy (vd `CO2003,MT1003`). Không tạo = theo dõi mọi môn đang học.
3. **Settings** → **Actions** → **General** → **Workflow permissions** → chọn **Read and write permissions** (để workflow commit lại `state.json`).
4. Tab **Actions** → bật workflow nếu GitHub hỏi → chọn **LMS Watch** → **Run workflow**. Lượt đầu nhận tin `✅ Bắt đầu theo dõi N môn trên LMS.` là xong.

### Lưu ý về lịch chạy (`cron`) trên GitHub Actions

- Workflow chạy 15 phút/lần từ 6:00–18:59 và 1 tiếng/lần ngoài giờ (giờ VN), nhưng **GitHub Actions cron không đảm bảo đúng từng phút** — vào giờ cao điểm có thể bị trễ 5–20 phút hoặc bỏ qua lượt.
- Nếu repo không có commit mới trong 60 ngày liên tiếp, GitHub có thể tự tạm dừng workflow theo lịch (chỉ cần vào tab Actions bật lại hoặc bấm Run workflow).

---

## 4b. Hẹn giờ bằng cron-job.org (thay cho cron của GitHub)

Tuỳ chọn: cron của GitHub hay trễ, muốn đúng giờ hơn thì gọi thêm workflow từ cron-job.org qua API.
- Token: github.com/settings/personal-access-tokens/new → Fine-grained, chỉ chọn repo của bạn, quyền **Actions: Read and write**.
- Job: `POST https://api.github.com/repos/<user>/<repo>/actions/workflows/watch.yml/dispatches`, header `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`, body `{"ref":"main"}`. Thành công trả `204`.
- Lịch: 15 phút/lần 6:00–18:59, 1 tiếng/lần ngoài giờ (≈1900 phút Actions/tháng, dưới mức miễn phí 2000 phút của repo private).

## 5. Dự phòng: Chạy định kỳ bằng Windows Task Scheduler

Nếu muốn chạy đúng giờ hơn ngay trên máy Windows (khi máy đang mở), tạo tác vụ chạy mỗi 15 phút bằng PowerShell (thay `C:\path\to\repo` bằng đường dẫn thư mục repo của bạn):

```powershell
schtasks /Create /TN "LMSWatch" /SC MINUTE /MO 15 /TR "cmd /c cd /d C:\path\to\repo && python -m lms_watch.main" /F
```

Kiểm tra chạy thử tác vụ ngay lập tức:

```powershell
schtasks /Run /TN "LMSWatch"
```

Xóa tác vụ khi không dùng nữa:

```powershell
schtasks /Delete /TN "LMSWatch" /F
```
