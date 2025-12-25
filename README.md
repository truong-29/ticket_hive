# 🎫 TicketHive - High Concurrency Ticketing System

[![CI](https://github.com/your-username/tickethive/actions/workflows/ci.yml/badge.svg)](https://github.com/your-username/tickethive/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-green.svg)](https://fastapi.tiangolo.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Hệ thống bán vé sự kiện trực tuyến hiệu năng cao, được thiết kế để xử lý tình huống **"1000 người cùng tranh mua 1 vé"** mà không bị lỗi dữ liệu. Response time < 200ms.

## 📋 Mục lục

- [Quick Start](#quick-start)
- [Tổng quan](#tổng-quan)
- [Kiến trúc hệ thống](#kiến-trúc-hệ-thống)
- [Công nghệ sử dụng](#công-nghệ-sử-dụng)
- [Cài đặt chi tiết](#cài-đặt-chi-tiết)
- [Cấu hình](#cấu-hình)
- [API Documentation](#api-documentation)
- [Monitoring](#monitoring)
- [Testing](#testing)
- [Cấu trúc dự án](#cấu-trúc-dự-án)
- [Đóng góp](#đóng-góp)
- [License](#license)

## Quick Start

```bash
# 1. Clone và cấu hình
git clone https://github.com/your-username/tickethive.git
cd tickethive
cp .env.example .env

# 2. Khởi động
docker-compose up -d

# 3. Chạy migrations
docker-compose exec backend alembic upgrade head

# 4. Truy cập
# Frontend: http://localhost
# API Docs: http://localhost/api/v1/docs
```

## Tổng quan

TicketHive giải quyết bài toán **race condition** trong việc đặt vé với các tính năng:

- ✅ **Distributed Locking** với Redis Redlock
- ✅ **Optimistic Locking** với version field
- ✅ **Database Transaction** với SELECT FOR UPDATE
- ✅ **Cache-Aside Pattern** cho hiệu năng cao
- ✅ **Async Task Processing** với Celery + RabbitMQ
- ✅ **Real-time Monitoring** với Prometheus + Grafana

### Tính năng chính

| Tính năng | Mô tả |
|-----------|-------|
| 🔐 Authentication | JWT-based với Access/Refresh tokens |
| 👥 User Management | Đăng ký, đăng nhập, phân quyền Admin/User |
| 🎪 Event Management | CRUD sự kiện với auto-generate tickets |
| 🎟️ Ticket Booking | Đặt vé an toàn với concurrency control |
| 📧 Email Notifications | Gửi email xác nhận qua Celery |
| 📊 Monitoring | Metrics, dashboards, health checks |

## Kiến trúc hệ thống

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              CLIENT LAYER                                    │
│                           ┌──────────────┐                                  │
│                           │  Web Browser │                                  │
│                           └──────┬───────┘                                  │
└──────────────────────────────────┼──────────────────────────────────────────┘
                                   │
┌──────────────────────────────────┼──────────────────────────────────────────┐
│                           REVERSE PROXY                                      │
│                        ┌─────────▼────────┐                                 │
│                        │   Nginx :80      │                                 │
│                        │  ┌───────────┐   │                                 │
│                        │  │ /api/* →  │   │                                 │
│                        │  │  Backend  │   │                                 │
│                        │  │ /* →      │   │                                 │
│                        │  │  Static   │   │                                 │
│                        │  └───────────┘   │                                 │
│                        └────────┬─────────┘                                 │
└─────────────────────────────────┼───────────────────────────────────────────┘
                                  │
┌─────────────────────────────────┼───────────────────────────────────────────┐
│                         APPLICATION LAYER                                    │
│    ┌────────────────────────────▼────────────────────────────┐              │
│    │              FastAPI Backend :8000                       │              │
│    │  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌─────────┐ │              │
│    │  │   Auth   │  │  Events  │  │  Orders  │  │ Health  │ │              │
│    │  │ Service  │  │ Service  │  │ Service  │  │  Check  │ │              │
│    │  └──────────┘  └──────────┘  └──────────┘  └─────────┘ │              │
│    └─────────────────────────────────────────────────────────┘              │
│                          │                                                   │
│    ┌─────────────────────▼─────────────────────┐                            │
│    │           Celery Worker                    │                            │
│    │  ┌──────────────────────────────────────┐ │                            │
│    │  │     Email Notification Tasks         │ │                            │
│    │  └──────────────────────────────────────┘ │                            │
│    └───────────────────────────────────────────┘                            │
└─────────────────────────────────────────────────────────────────────────────┘
                                  │
┌─────────────────────────────────┼───────────────────────────────────────────┐
│                            DATA LAYER                                        │
│  ┌──────────────────┐  ┌───────▼──────┐  ┌──────────────────┐               │
│  │   CockroachDB    │  │    Redis     │  │    RabbitMQ      │               │
│  │     Cloud        │  │    Cloud     │  │     :5672        │               │
│  │  ┌────────────┐  │  │ ┌──────────┐ │  │  ┌────────────┐  │               │
│  │  │   Users    │  │  │ │  Cache   │ │  │  │   Task     │  │               │
│  │  │   Events   │  │  │ │  Locks   │ │  │  │   Queue    │  │               │
│  │  │   Tickets  │  │  │ └──────────┘ │  │  └────────────┘  │               │
│  │  │   Orders   │  │  │              │  │                  │               │
│  │  └────────────┘  │  │              │  │                  │               │
│  └──────────────────┘  └──────────────┘  └──────────────────┘               │
└─────────────────────────────────────────────────────────────────────────────┘
                                  │
┌─────────────────────────────────┼───────────────────────────────────────────┐
│                          MONITORING LAYER                                    │
│         ┌───────────────────────▼────────────────────────┐                  │
│         │              Prometheus :9090                   │                  │
│         │         (Metrics Collection)                    │                  │
│         └───────────────────────┬────────────────────────┘                  │
│                                 │                                            │
│         ┌───────────────────────▼────────────────────────┐                  │
│         │               Grafana :3000                     │                  │
│         │           (Visualization)                       │                  │
│         └────────────────────────────────────────────────┘                  │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Data Flow: Ticket Booking

```
User Request → Nginx → FastAPI → Acquire Redis Lock
                                       ↓
                              BEGIN TRANSACTION
                                       ↓
                         SELECT FOR UPDATE tickets
                                       ↓
                    ┌──────────────────┴──────────────────┐
                    ↓                                      ↓
            Tickets Available                      No Tickets
                    ↓                                      ↓
           UPDATE ticket status                    ROLLBACK
           CREATE order                                    ↓
           COMMIT                                  Release Lock
                    ↓                                      ↓
           Queue Email Task                        409 Conflict
                    ↓
           Release Lock
                    ↓
           201 Created
```

## Công nghệ sử dụng

| Layer | Technology | Purpose |
|-------|------------|---------|
| Backend | FastAPI (Python 3.10+) | High-performance API framework |
| Database | CockroachDB Cloud | Distributed SQL database |
| Cache & Lock | Redis Cloud | Caching và distributed locking |
| Message Queue | RabbitMQ + Celery | Async task processing |
| Reverse Proxy | Nginx | Load balancing, static files |
| Monitoring | Prometheus + Grafana | Metrics và visualization |
| Containerization | Docker + Docker Compose | Development và deployment |
| CI/CD | GitHub Actions | Automated testing và linting |

## Cài đặt chi tiết

### Yêu cầu hệ thống

- Docker 20.10+
- Docker Compose 2.0+
- Git

### Bước 1: Clone repository

```bash
git clone https://github.com/your-username/tickethive.git
cd tickethive
```

### Bước 2: Cấu hình environment

```bash
cp .env.example .env
```

Chỉnh sửa `.env` với các giá trị quan trọng:
- `DATABASE_URL`: Connection string tới CockroachDB
- `REDIS_URL`: Connection string tới Redis  
- `JWT_SECRET_KEY`: Generate với `openssl rand -hex 32`

### Bước 3: Khởi động hệ thống

```bash
# Khởi động tất cả services
docker-compose up -d

# Xem logs
docker-compose logs -f

# Kiểm tra trạng thái
docker-compose ps
```

### Bước 4: Chạy database migrations

```bash
docker-compose exec backend alembic upgrade head
```

### Bước 5: Truy cập ứng dụng

| Service | URL | Credentials |
|---------|-----|-------------|
| Frontend | http://localhost | - |
| API Docs | http://localhost/api/v1/docs | - |
| Health Check | http://localhost/health | - |
| RabbitMQ | http://localhost:15672 | guest/guest |
| Prometheus | http://localhost:9090 | - |
| Grafana | http://localhost:3000 | admin/admin |

### Dừng hệ thống

```bash
# Dừng services
docker-compose down

# Dừng và xóa data
docker-compose down -v
```

## Cấu hình

### Environment Variables

| Variable | Default | Mô tả |
|----------|---------|-------|
| `APP_NAME` | TicketHive | Tên ứng dụng |
| `DEBUG` | false | Chế độ debug |
| `API_V1_PREFIX` | /api/v1 | Prefix cho API v1 |
| `DATABASE_URL` | - | Connection string CockroachDB |
| `DB_POOL_SIZE` | 5 | Số connection trong pool |
| `DB_MAX_OVERFLOW` | 10 | Số connection overflow tối đa |
| `REDIS_URL` | - | Connection string Redis |
| `REDIS_LOCK_TIMEOUT` | 10 | Timeout cho distributed lock (seconds) |
| `CACHE_TTL` | 300 | Cache TTL (seconds) |
| `JWT_SECRET_KEY` | - | Secret key cho JWT signing |
| `JWT_ALGORITHM` | HS256 | Algorithm cho JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 30 | Thời gian hết hạn access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | 7 | Thời gian hết hạn refresh token |
| `RATE_LIMIT_PER_MINUTE` | 100 | Giới hạn request/phút |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | 5 | Giới hạn login/phút |
| `CELERY_BROKER_URL` | - | RabbitMQ connection string |
| `CORS_ORIGINS` | http://localhost | Allowed origins |

## API Documentation

Truy cập Swagger UI tại: **http://localhost/api/v1/docs**

### Endpoints

#### Authentication
| Method | Endpoint | Auth | Mô tả |
|--------|----------|------|-------|
| POST | `/api/v1/auth/register` | Public | Đăng ký tài khoản |
| POST | `/api/v1/auth/login` | Public | Đăng nhập |
| POST | `/api/v1/auth/refresh` | Public | Refresh access token |

#### Events
| Method | Endpoint | Auth | Mô tả |
|--------|----------|------|-------|
| GET | `/api/v1/events` | Public | Danh sách sự kiện |
| GET | `/api/v1/events/{id}` | Public | Chi tiết sự kiện |
| POST | `/api/v1/events` | Admin | Tạo sự kiện |
| PUT | `/api/v1/events/{id}` | Admin | Cập nhật sự kiện |
| DELETE | `/api/v1/events/{id}` | Admin | Xóa sự kiện |

#### Orders
| Method | Endpoint | Auth | Mô tả |
|--------|----------|------|-------|
| POST | `/api/v1/orders/book` | User | Đặt vé |
| GET | `/api/v1/orders` | User | Danh sách đơn hàng |
| GET | `/api/v1/orders/{id}` | User | Chi tiết đơn hàng |
| POST | `/api/v1/orders/{id}/cancel` | User | Hủy đơn hàng |

#### System
| Method | Endpoint | Auth | Mô tả |
|--------|----------|------|-------|
| GET | `/health` | Public | Health check |
| GET | `/metrics` | Public | Prometheus metrics |

### Ví dụ Request

```bash
# Đăng ký
curl -X POST http://localhost/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "securepassword123"}'

# Đăng nhập
curl -X POST http://localhost/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "user@example.com", "password": "securepassword123"}'

# Đặt vé (cần access_token)
curl -X POST http://localhost/api/v1/orders/book \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <access_token>" \
  -d '{"event_id": "<event_uuid>", "ticket_ids": ["<ticket_uuid>"]}'
```

## Monitoring

### Prometheus Metrics

Metrics tại `/metrics`:
- `http_requests_total` - Tổng số requests
- `http_request_duration_seconds` - Thời gian xử lý
- `booking_success_total` - Booking thành công
- `booking_failure_total` - Booking thất bại
- `lock_acquisition_duration_seconds` - Thời gian acquire lock

### Grafana Dashboards

Truy cập **http://localhost:3000** (admin/admin)

Pre-configured dashboards:
- **TicketHive Overview** - Request rate, response time, error rate
- **Booking Metrics** - Success/failure rates, concurrency stats

### Health Check

```bash
curl http://localhost/health
```

## Testing

```bash
cd backend

# Chạy tất cả tests
pytest

# Với coverage
pytest --cov=app --cov-report=html

# Chạy theo loại
pytest tests/unit/
pytest tests/property/
pytest tests/integration/
```

Target coverage: **60%** minimum

## Cấu trúc dự án

```
tickethive/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── v1/
│   │   │   │   └── endpoints/
│   │   │   │       ├── auth.py
│   │   │   │       ├── events.py
│   │   │   │       └── orders.py
│   │   │   └── deps.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── metrics.py
│   │   │   └── rate_limit.py
│   │   ├── db/
│   │   │   ├── base.py
│   │   │   ├── session.py
│   │   │   └── redis.py
│   │   ├── models/
│   │   │   ├── user.py
│   │   │   ├── event.py
│   │   │   ├── ticket.py
│   │   │   └── order.py
│   │   ├── schemas/
│   │   │   ├── user_schema.py
│   │   │   ├── event_schema.py
│   │   │   ├── ticket_schema.py
│   │   │   └── order_schema.py
│   │   ├── services/
│   │   │   ├── auth_service.py
│   │   │   ├── event_service.py
│   │   │   ├── order_service.py
│   │   │   └── lock_service.py
│   │   ├── tasks/
│   │   │   ├── celery_app.py
│   │   │   └── email_tasks.py
│   │   └── main.py
│   ├── alembic/
│   │   └── versions/
│   ├── tests/
│   │   ├── unit/
│   │   ├── property/
│   │   ├── integration/
│   │   └── conftest.py
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── pyproject.toml
│   └── seed_data.py
├── frontend/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   ├── auth.js
│   │   ├── config.js
│   │   └── main.js
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── event.html
│   ├── order.html
│   ├── orders.html
│   ├── Dockerfile
│   └── nginx.conf
├── nginx/
│   └── nginx.conf
├── prometheus/
│   └── prometheus.yml
├── grafana/
│   ├── dashboards/
│   │   └── tickethive.json
│   └── provisioning/
├── .github/
│   └── workflows/
│       └── ci.yml
├── docker-compose.yml
├── .env.example
├── run.py
└── setup.py
```

## Đóng góp

1. Fork repository
2. Tạo feature branch: `git checkout -b feature/amazing-feature`
3. Commit changes: `git commit -m 'feat: Add amazing feature'`
4. Push to branch: `git push origin feature/amazing-feature`
5. Tạo Pull Request

### Code Style

- Python: PEP 8, Black formatter
- Linting: flake8
- Type hints: Required for all public functions

### Commit Convention

```
feat: Add new feature
fix: Bug fix
docs: Documentation changes
test: Add or update tests
refactor: Code refactoring
chore: Maintenance tasks
```

## License

MIT License - xem file [LICENSE](LICENSE) để biết thêm chi tiết.

---

Made with ❤️ by TicketHive Team
