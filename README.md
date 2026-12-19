# financial-operation-agent

Nền tảng vận hành case tài chính (tranh chấp thanh toán, đổi người thụ hưởng, bồi thường bảo hiểm xe) có "agent" hỗ trợ phân tích nhưng **không bao giờ tự giải ngân**: mọi khoản hoàn tiền, chi trả hay giải phóng tiền đều phải qua quyết định của một người duyệt độc lập và được ghi audit.

- **Backend:** FastAPI, SQLAlchemy 2, PostgreSQL, JWT (`financial-operation-agent-be/`)
- **Frontend:** Next.js 16, React 19, TypeScript (`financial-operation-agent-fe/`)

> Phần "agent" hiện là một bộ luật cố định (`app/policy.py`), không gọi mô hình AI nào. Cách này giúp kết quả kiểm tra được, test được và audit được.

## Tính năng

- Tạo case, che dữ liệu khách hàng trên mọi màn hình: tên, mã khách hàng, mã giao dịch, cùng số dài (điện thoại, CCCD, số thẻ) và email trong mô tả. Approver, compliance và admin xem được bản gốc, mỗi lần xem được ghi audit.
- Phân tích theo policy: tính điểm rủi ro, đề xuất draft (`temporary_hold`, `refund_draft`, `case_package`) và chuyển case cần duyệt sang `review_required`.
- Người duyệt ra quyết định: duyệt, từ chối, escalate, đóng. Mỗi thao tác ghi vào audit trail.
- Quản trị người dùng: admin tạo tài khoản với mật khẩu tạm (bắt đổi ở lần đăng nhập đầu), gán vai trò, khoá tài khoản, đặt lại mật khẩu. Mọi thay đổi được ghi vào lịch sử tài khoản.

## Vai trò và quy tắc

| Vai trò | Tạo case | Chạy phân tích | Ra quyết định | Xem audit | Quản lý user |
|---|:-:|:-:|:-:|:-:|:-:|
| operations | ✓ | ✓ | | ✓ | |
| analyst | ✓ | ✓ | | ✓ | |
| approver | | | ✓ | ✓ | |
| compliance | | | | ✓ | |
| admin | ✓ | ✓ | ✓ | ✓ | ✓ |

Các quy tắc được kiểm tra ở API (giao diện chỉ phản ánh lại):

1. **Mọi case đều cần người quyết định.** Phân tích chỉ chuyển case sang `in_review` hoặc `review_required`; không có đường nào để agent tự giải ngân.
2. **Ngưỡng giá trị cao:** từ 5.000.000 VND hoặc 200 USD trở lên thì case bị gắn rủi ro cao và `review_required`. Tiền tệ lạ bị coi là giá trị cao. Thiếu mã giao dịch ở tranh chấp thanh toán cũng vậy.
3. **Tách bạch nhiệm vụ:** ai đã tạo, phân tích (kể cả các lần phân tích trước) hoặc escalate một case thì không được ra quyết định cho case đó, kể cả admin. Danh sách này đọc từ audit trail nên không bị ghi đè.
4. **Escalate:** case `escalated` chỉ admin (khác người đã escalate) mới quyết định được.
5. **Quyết định là cuối cùng:** case đã duyệt, từ chối hoặc đóng không thể bị phân tích lại để mở lại.
6. **Chống ghi đè:** mỗi quyết định gửi kèm `version` của case mà người dùng đang xem. Nếu người khác đã thay đổi case, API trả 409 và giao diện tải lại bản mới.

## Chạy nhanh bằng Docker Compose

```bash
docker compose up -d --build
```

- Giao diện: http://localhost:3000
- API và tài liệu Swagger: http://localhost:8000/docs

Compose chạy ở chế độ `development` nên tự tạo dữ liệu mẫu và các tài khoản demo, mật khẩu chung `DemoPass123!`:

| Email | Vai trò |
|---|---|
| admin@finops.local | admin |
| approver@finops.local | approver |
| analyst@finops.local | analyst |
| ops@finops.local | operations |
| compliance@finops.local | compliance |

Thử luồng đầy đủ: đăng nhập `ops@finops.local`, tạo case 6.000.000 VND, bấm **Run agent analysis**, đăng xuất rồi đăng nhập `approver@finops.local` để duyệt.

Compose chỉ mở cổng 3000 và 8000 trên máy đang chạy (`127.0.0.1`).

## Chạy từng phần khi phát triển

Backend (Python 3.12+ và một PostgreSQL đang chạy):

```bash
cd financial-operation-agent-be
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # rồi sửa DATABASE_URL nếu cần
set -a; source .env; set +a
python -m app.migrate  # tạo hoặc nâng cấp schema
uvicorn app.main:create_app --factory --reload
```

Frontend (Node 20.9+):

```bash
cd financial-operation-agent-fe
npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

## Biến môi trường của backend

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ENVIRONMENT` | `production` | `development` (hoặc `dev`, `local`) bật dữ liệu demo, Swagger, tự chạy migration và cho phép thiếu `JWT_SECRET` (khi đó mỗi lần khởi động dùng một secret ngẫu nhiên). |
| `DATABASE_URL` | `postgresql+psycopg://financial:financial@db:5432/financial_ops` | Chuỗi kết nối SQLAlchemy. |
| `JWT_SECRET` | (bắt buộc ngoài development) | Tối thiểu 32 ký tự ngẫu nhiên, ví dụ `openssl rand -hex 32`. |
| `TOKEN_TTL_HOURS` | `8` | Thời hạn phiên đăng nhập. |
| `CORS_ORIGINS` | `http://localhost:3000` | Danh sách origin của frontend, cách nhau bằng dấu phẩy. Không cho `*` ở production. |
| `SEED_DEMO_DATA` | bật ở development | Tạo tài khoản demo và case mẫu. Bị từ chối ở production. |
| `ALLOW_REGISTRATION` | bật ở development, tắt ở production | Cho phép tự đăng ký tài khoản vai trò operations. |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | trống | Tạo admin đầu tiên khi khởi động (mật khẩu tối thiểu 12 ký tự). |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_SECONDS` | `5`, `900` | Số lần đăng nhập tối đa cho mỗi cặp IP và email trong cửa sổ thời gian. Mỗi email bị giới hạn gấp 4 lần con số này trên mọi IP, mỗi IP gấp 10 lần trên mọi email. |
| `AUTO_MIGRATE` | bật ở development | Chạy migration khi API khởi động. Production nên chạy `python -m app.migrate` riêng (Docker image đã làm vậy). |
| `ENABLE_DOCS` | bật ở development | Mở `/docs`, `/redoc`, `/openapi.json`. |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` trong Docker | Địa chỉ reverse proxy được tin để đọc IP thật của client (`X-Forwarded-For`). Không đặt `*` khi cổng API còn truy cập trực tiếp được. |

Frontend chỉ cần `NEXT_PUBLIC_API_URL`, được đóng vào bundle lúc build (trong Docker là build arg).

## Triển khai production

Backend dừng khởi động nếu cấu hình không an toàn. Tối thiểu cần:

```bash
ENVIRONMENT=production
JWT_SECRET=$(openssl rand -hex 32)
DATABASE_URL=postgresql+psycopg://...
CORS_ORIGINS=https://finops.example.com
BOOTSTRAP_ADMIN_EMAIL=admin@example.com
BOOTSTRAP_ADMIN_PASSWORD=<mật khẩu mạnh>
```

Sau khi admin đăng nhập, vào **Users & roles** để tạo tài khoản cho đồng nghiệp với mật khẩu tạm và vai trò phù hợp. Người dùng phải đổi mật khẩu ở lần đăng nhập đầu. Lưu ý:

- **Migration:** schema do Alembic quản lý (`app/migrations`). Image Docker chạy `python -m app.migrate` trước khi khởi động. Database tạo bởi các bản cũ (chưa có lịch sử migration) được tự nhận diện và nâng cấp tại chỗ, dữ liệu cũ giữ nguyên.
- **Reverse proxy:** đặt `FORWARDED_ALLOW_IPS` là IP của proxy và không mở cổng 8000 ra ngoài, nếu không mọi người dùng sẽ chung một IP và có thể khoá lẫn nhau khi đăng nhập sai.
- **Một worker:** bộ đếm đăng nhập nằm trong bộ nhớ của một tiến trình. Muốn chạy nhiều worker hoặc nhiều máy, cần chuyển bộ đếm sang Redis.
- Token đăng nhập lưu trong `localStorage`; giao diện gửi kèm Content-Security-Policy để giảm rủi ro XSS. Đổi mật khẩu, đặt lại mật khẩu hoặc khoá tài khoản sẽ vô hiệu mọi token cũ ngay lập tức.

## API chính

| Method | Đường dẫn | Quyền |
|---|---|---|
| GET | `/health` | công khai, kiểm tra cả database |
| GET | `/meta` | công khai: có cho đăng ký không, có đang chạy demo không |
| POST | `/auth/register`, `/auth/login` | công khai |
| GET | `/auth/me` | đã đăng nhập |
| POST | `/auth/change-password` | đã đăng nhập |
| GET | `/cases?status=&status=&limit=&offset=` | đã đăng nhập |
| GET | `/cases/{id}` | đã đăng nhập |
| GET | `/cases/{id}/pii` | approver, compliance, admin (ghi audit) |
| POST | `/cases` | operations, analyst, admin |
| POST | `/cases/{id}/analyse` | operations, analyst, admin; body tuỳ chọn `{"version": n}` |
| POST | `/cases/{id}/decision` | approver, admin; body `{"decision", "note", "version"}` |
| GET | `/cases/{id}/audit` | mọi vai trò |
| GET, POST | `/users` | admin |
| PATCH | `/users/{id}` | admin (vai trò, khoá tài khoản) |
| POST | `/users/{id}/reset-password` | admin |
| GET | `/users/audit` | admin, compliance |

## Kiểm thử

```bash
# Backend: lint + test (SQLite trong bộ nhớ)
cd financial-operation-agent-be && ruff check . && ruff format --check . && pytest
# Chạy cùng bộ test trên PostgreSQL. Dùng database riêng có chữ "test" trong tên:
# test xoá toàn bộ bảng, và sẽ từ chối chạy trên database khác.
createdb financial_ops_test
TEST_DATABASE_URL=postgresql+psycopg://financial:financial@localhost:5432/financial_ops_test pytest

# Frontend
cd financial-operation-agent-fe && npm run lint && npm run typecheck && npm test && npm run build
```

GitHub Actions (`.github/workflows/ci.yml`) chạy các bước trên, kiểm tra lỗ hổng thư viện (`pip-audit`, `npm audit`), chạy test backend trên PostgreSQL thật, rồi dựng toàn bộ stack bằng Docker Compose và đi hết một vòng tạo, phân tích, duyệt case qua API.
