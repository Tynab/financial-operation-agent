# financial-operation-agent

Nền tảng vận hành case tài chính (tranh chấp thanh toán, đổi người thụ hưởng, bồi thường bảo hiểm xe) có "agent" hỗ trợ phân tích nhưng **không bao giờ tự giải ngân**: mọi khoản hoàn tiền, chi trả hay giải phóng tiền đều phải qua quyết định của một người duyệt độc lập và được ghi audit.

- **Backend:** FastAPI, SQLAlchemy 2, PostgreSQL, JWT (`financial-operation-agent-be/`)
- **Frontend:** Next.js 16, React 19, TypeScript (`financial-operation-agent-fe/`)

> Phần "agent" hiện là một bộ luật cố định (`app/policy.py`), không gọi mô hình AI nào. Cách này giúp kết quả kiểm tra được, test được và audit được.

## Tính năng

- Tạo case, che dữ liệu khách hàng (tên, mã khách hàng, mã giao dịch) trên mọi màn hình.
- Phân tích theo policy: tính điểm rủi ro, đề xuất draft (`temporary_hold`, `refund_draft`, `case_package`) và chuyển case cần duyệt sang `review_required`.
- Người duyệt ra quyết định: duyệt, từ chối, escalate, đóng. Mỗi thao tác ghi vào audit trail.
- Trang quản trị người dùng: admin gán vai trò và khoá tài khoản.

## Vai trò và quy tắc

| Vai trò | Tạo case | Chạy phân tích | Ra quyết định | Xem audit | Quản lý user |
|---|:-:|:-:|:-:|:-:|:-:|
| operations | ✓ | ✓ | | ✓ | |
| analyst | ✓ | ✓ | | ✓ | |
| approver | | | ✓ | ✓ | |
| compliance | | | | ✓ | |
| admin | ✓ | ✓ | ✓ | ✓ | ✓ |

Các quy tắc được kiểm tra ở API (giao diện chỉ phản ánh lại):

1. **Ngưỡng giá trị cao:** từ 5.000.000 VND hoặc 200 USD trở lên thì case phải chờ duyệt. Tiền tệ lạ bị coi là giá trị cao.
2. **Thiếu mã giao dịch** ở tranh chấp thanh toán cũng phải chờ duyệt.
3. **Tách bạch nhiệm vụ:** người tạo hoặc người chạy phân tích một case không được tự ra quyết định cho case đó, kể cả admin.
4. **Quyết định là cuối cùng:** case đã duyệt, từ chối hoặc đóng không thể bị phân tích lại để mở lại. Case `escalated` vẫn được người duyệt khác quyết định tiếp.
5. **Chống ghi đè đồng thời:** nếu hai người cùng sửa một case, người lưu sau nhận lỗi 409 thay vì ghi đè.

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

## Chạy từng phần khi phát triển

Backend (Python 3.12+ và một PostgreSQL đang chạy):

```bash
cd financial-operation-agent-be
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env   # rồi sửa DATABASE_URL nếu cần
set -a; source .env; set +a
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
| `ENVIRONMENT` | `production` | `development` bật dữ liệu demo và cho phép thiếu `JWT_SECRET`. |
| `DATABASE_URL` | `postgresql+psycopg://financial:financial@db:5432/financial_ops` | Chuỗi kết nối SQLAlchemy. |
| `JWT_SECRET` | (bắt buộc ngoài development) | Tối thiểu 32 ký tự ngẫu nhiên, ví dụ `openssl rand -hex 32`. |
| `TOKEN_TTL_HOURS` | `8` | Thời hạn phiên đăng nhập. |
| `CORS_ORIGINS` | `http://localhost:3000` | Danh sách origin của frontend, cách nhau bằng dấu phẩy. Không cho `*` ở production. |
| `SEED_DEMO_DATA` | bật ở development | Tạo tài khoản demo và case mẫu. Bị từ chối ở production. |
| `ALLOW_REGISTRATION` | bật ở development, tắt ở production | Cho phép tự đăng ký tài khoản vai trò operations. |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | trống | Tạo admin đầu tiên khi khởi động (mật khẩu tối thiểu 12 ký tự). |
| `LOGIN_MAX_ATTEMPTS`, `LOGIN_WINDOW_SECONDS` | `5`, `900` | Số lần đăng nhập sai tối đa theo IP và email trong cửa sổ thời gian. |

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

Sau khi admin đăng nhập, vào **Users & roles** để gán vai trò approver, analyst, compliance cho các tài khoản khác. Lưu ý:

- Bộ đếm đăng nhập sai nằm trong bộ nhớ của một tiến trình. Nếu chạy nhiều worker hoặc nhiều máy, cần chuyển bộ đếm sang Redis hoặc chặn ở reverse proxy.
- Schema được tạo bằng `create_all` khi khởi động, chưa có migration. Đổi cấu trúc bảng trên database đã có dữ liệu cần thêm Alembic.
- Token đăng nhập đang lưu trong `localStorage` của trình duyệt.

## API chính

| Method | Đường dẫn | Quyền |
|---|---|---|
| GET | `/health` | công khai, kiểm tra cả database |
| GET | `/meta` | công khai: có cho đăng ký không, có đang chạy demo không |
| POST | `/auth/register`, `/auth/login` | công khai |
| GET | `/auth/me` | đã đăng nhập |
| GET | `/cases?status=&limit=&offset=` | đã đăng nhập |
| GET | `/cases/{id}` | đã đăng nhập |
| POST | `/cases` | operations, analyst, admin |
| POST | `/cases/{id}/analyse` | operations, analyst, admin |
| POST | `/cases/{id}/decision` | approver, admin (khác người tạo và người phân tích) |
| GET | `/cases/{id}/audit` | mọi vai trò |
| GET, PATCH | `/users`, `/users/{id}` | admin |

## Kiểm thử

```bash
# Backend: lint + test (SQLite trong bộ nhớ)
cd financial-operation-agent-be && ruff check . && ruff format --check . && pytest
# Chạy cùng bộ test trên PostgreSQL
TEST_DATABASE_URL=postgresql+psycopg://financial:financial@localhost:5432/financial_ops pytest

# Frontend
cd financial-operation-agent-fe && npm run lint && npm run typecheck && npm test && npm run build
```

GitHub Actions (`.github/workflows/ci.yml`) chạy các bước trên, chạy test backend trên PostgreSQL thật, rồi dựng toàn bộ stack bằng Docker Compose và đi hết một vòng tạo, phân tích, duyệt case qua API.
