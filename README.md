# CampusPrint Backend - CRUD & Integration Testing Demo

**IIT, University of Dhaka | Web Technology Lab | Backend demonstration**

Standalone classroom project implementing **two CampusPrint features** using **Python + FastAPI + Pydantic**. Integration tests use **pytest + FastAPI TestClient (HTTPX)** to automatically perform the HTTP calls that would otherwise be tested manually in Postman.

The implementation is original to this demo and independent of the reference Node.js repository.

## Features

**Feature 1 - Print options & pricing (Admin CRUD)**

| Method | Route | Why |
|---|---|---|
| POST | `/api/print-options` | Create option (201) |
| GET | `/api/print-options` | List with category, availability, sorting and pagination (200) |
| GET | `/api/print-options/{id}` | Read one option (200/404) |
| PUT | `/api/print-options/{id}` | Replace all editable fields (200) |
| PATCH | `/api/print-options/{id}` | Update selected fields (200) |
| DELETE | `/api/print-options/{id}` | Delete option (204/409 when referenced) |

**Feature 2 - Student print orders (CRUD + quote + status)**

| Method | Route | Why |
|---|---|---|
| POST | `/api/orders` | Create an order; automatically calculate BDT price (201) |
| GET | `/api/orders` | List only your orders (admins see all), filter and paginate (200) |
| GET | `/api/orders/{id}` | Read one order (200/403/404) |
| PUT | `/api/orders/{id}` | Replace editable details of own DRAFT order (200) |
| PATCH | `/api/orders/{id}` | Update some details, recalculate quote (200) |
| DELETE | `/api/orders/{id}` | Delete your own DRAFT order (204) |
| PATCH | `/api/orders/{id}/status` | Valid transitions by USER or ADMIN role (200/403/409) |

**Quote example:** 20 pages x 2 BDT x 2 copies + 35 BDT binding x 2 copies = **150 BDT**. Prices are integers in BDT to avoid floating-point rounding issues. An existing quote retains its price snapshot when catalog rates change; a draft edit recalculates using current rates.

## Quick start

Requires Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest -v                 # AUTOMATED TESTS; no Postman needed
python -m scripts.demo              # Step-by-step demo of HTTP status codes
cp .env.example .env
```

Generate a random session secret and set it as `SESSION_SECRET` in `.env`.

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000**. Register an account, sign in, and open the interactive API at **http://127.0.0.1:8000/docs**. Swagger on the same origin sends the session cookie automatically. Keep the address consistent with `APP_ORIGIN`, including the hostname and port.

## Accounts and permissions

| Role | Permissions |
|---|---|
| USER | Browse print options. Create, read, edit, and delete own draft orders, submit drafts, and cancel submitted orders. |
| ADMIN | Browse and manage the print catalogue and pricing, view all orders, and advance submitted orders through printing, ready, and collected. |

Public registration always creates a USER. To create an ADMIN, use an unused email and run this from the project directory.

```bash
python -m scripts.create_admin admin@example.com
```

| Method | Route | Behavior |
|---|---|---|
| GET, POST | `/register` | Show the form or create a USER account |
| GET, POST | `/login` | Show the form or start a signed-in session |
| POST | `/logout` | Revoke the session, clear its cookie, and redirect to login |
| GET, POST | `/forgot-password` | Show the form or request a reset email |
| GET, POST | `/reset-password` | Show the form or set a new password using the emailed token |
| GET | `/api/auth/me` | Return the signed-in account ID, email, and role |

The browser forms send URL-encoded fields. For client scripts, send the session cookie and an `Origin` matching `APP_ORIGIN` on every write. CampusPrint compares the origin to protect cookie-authenticated requests against cross-site writes.

## Email and database setup

| Setting | Value |
|---|---|
| `APP_ORIGIN` | The exact public HTTPS origin, or `http://127.0.0.1:8000` for local development |
| `SESSION_SECRET` | A stable random secret of at least 32 bytes. Rotating it invalidates active sessions and reset links. |
| `AUTH_DATABASE` | SQLite file on persistent storage. The default is `data/auth.sqlite3`. |
| `SMTP_HOST`, `SMTP_PORT` | Your SMTP provider's host and port. The default port is `587`. |
| `SMTP_SECURITY` | `starttls` for port 587 or `tls` for implicit TLS, commonly port 465 |
| `SMTP_USERNAME`, `SMTP_PASSWORD` | Credentials from your SMTP provider |
| `SMTP_FROM` | A sender verified with that provider, such as `CampusPrint <accounts@example.com>` |

For local reset-email testing with an already-running Mailpit, use `SMTP_HOST=127.0.0.1`, `SMTP_PORT=1025`, `SMTP_SECURITY=plain`, and `SMTP_FROM=campusprint@example.com`. Then open the Mailpit inbox at **http://127.0.0.1:8025**. When SMTP is absent, registration and login remain available and the reset form reports email as unavailable.

The SQLite schema stores account IDs, normalized emails, Argon2id password hashes, roles, reset token digests and expiration times, and session token digests. Sessions expire after eight hours. Emails contain a single-use, 20-minute reset link, and accepting it immediately revokes every session for the account. Authentication persists across restarts. The existing order and catalogue demo uses an in-memory store.

For a public deployment, configure HTTPS, trusted proxy forwarding, request size limits, persistent storage with backups, and a working SMTP sender. Run a single Uvicorn worker so the demo order and catalogue store is shared by requests within that process.

## How integration testing replaces Postman

`tests/` uses a **fresh FastAPI application, temporary SQLite accounts, and fresh in-memory order and catalogue data in every test**. FastAPI's `TestClient` sends full HTTP requests through the routes, role checks, Pydantic validation and business logic, then pytest asserts the status code and JSON response. Tests cover complete CRUD lifecycles, negative validation, forbidden access, ownership, filtering, duplicate codes, pricing snapshots and workflow transitions.

```python
response = client.post('/api/orders', headers=student_session_headers, json={
    'document_name':'assignment.pdf', 'pages':20, 'copies':2,
    'print_option_id':1, 'binding_option_id':2
})
assert response.status_code == 201
assert response.json()['data']['total_price_bdt'] == 150
```

**Complete CRUD demonstration:** `tests/test_orders.py::test_full_order_crud_lifecycle_and_quote` and `tests/test_print_options.py::test_complete_option_crud_lifecycle` send `POST -> GET -> PUT -> PATCH -> DELETE -> GET (404)` automatically.

### Test case matrix

See [`TEST_CASES.md`](TEST_CASES.md) for the table of expected success and failure responses.

### CI

On each push or pull request, `.github/workflows/tests.yml` installs requirements and runs `python -m pytest -v`. Inspect the Actions tab after publishing to GitHub to confirm the checks pass there too.

## Viva script (30 seconds)

> Sir, I implemented two CampusPrint backend features: Print Option Management and Print Order Management. FastAPI defines the GET, POST, PUT, PATCH and DELETE routes. Pydantic validates inputs. Email sign-in creates a server-side session. The USER and ADMIN roles enforce permissions and order ownership. The order service automatically calculates the price. I used pytest and FastAPI TestClient for integration testing; tests send real HTTP requests to the application without starting a separate server, check JSON and status codes, and automatically cover the full CRUD lifecycle plus failure cases. I can show the routes, test files and execute `python -m pytest -v`.

## Folder guide

- `app/options.py` - feature 1 endpoint implementation
- `app/orders.py` - feature 2 endpoint implementation + quote/workflow
- `app/models.py` - request/data validation
- `app/auth.py` - session, origin, and role checks
- `app/auth_store.py` - SQLite account, reset, and session operations
- `app/auth_views.py` and `app/templates/` - browser forms and account pages
- `app/reset_email.py` - SMTP delivery
- `app/storage.py` - testable in-memory data store
- `tests/` - automated integration tests
- `scripts/demo.py` - one-command classroom scenario
- `.github/workflows/tests.yml` - GitHub Actions test run

## Publish as a public GitHub repo

Create a **public** repository named `campusprint-backend-demo` on GitHub **without** auto-generating a README or .gitignore, then from this directory run:

```bash
git init
git add .
git commit -m "Implement CampusPrint CRUD API and integration tests"
git branch -M main
git remote add origin https://github.com/Rokib1605/campusprint-backend-demo.git
git push -u origin main
```

The target account is `Rokib1605`. GitHub must have the new public repository created first. Do not upload the `.venv/` directory.
