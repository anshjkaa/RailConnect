# RailConnect

## Project background

The original starter description was: Hands-on backend starter using FastAPI, SQLModel, PostgreSQL/SQLite, Bcrypt, and Python-Jose for authentication and CRUD operations. The current RailConnect implementation details, dependencies, setup, and authentication behavior are documented below.


A hands-on railway reservation backend built with Python, FastAPI, SQLModel, and SQLite. It provides authentication and CRUD APIs, with passenger/admin roles, Argon2 password hashes, signed JWT access tokens, station and train administration, search, booking, unique PNRs, cancellation, ownership checks, and serialized SQLite seat allocation.

> **Scope:** This is a college project, not a production railway system. It has no payments, ticketing-provider integration, email verification, refresh tokens, rate limiting, migrations, or real-time inventory across multiple database servers. SQLite write serialization suits this single-file demo; a high-volume deployment should use a server database and reviewed transaction/migration design.

## Requirements

- Python 3.12+ (tested here with Python 3.14.7 on macOS Apple Silicon)
- pip

## Setup on macOS/Linux

```bash
cd /path/to/RailConnect
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Edit `.env` before starting. Generate a strong secret with:

```bash
python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

Use a different strong password for the admin. Keep `.env` private; it is ignored by Git. Never paste real secrets into screenshots, commits, or a public repository.

Initialize the configured admin once:

```bash
python -m scripts.init_admin
```

The operation is idempotent. It creates an administrator when the configured email is unused and refuses to silently promote an existing passenger account. It does not reset an existing administrator's password. The initializer reads `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `.env` (or the process environment). Keep those values controlled by the project owner. Passwords are never returned by the API.

## Run

```bash
source .venv/bin/activate
uvicorn app.main:app --reload
```

- API: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- ReDoc: http://127.0.0.1:8000/redoc
- OpenAPI schema: http://127.0.0.1:8000/openapi.json

## Tests

```bash
source .venv/bin/activate
pytest -q
```

Tests use a disposable SQLite database file and include auth/hash and JWT expiry checks, role restrictions, duplicate handling, station/train reads and train create/update/delete behavior, invalid route/date/input handling, search, booking history and ownership checks, cancellation and seat restoration, and parallel requests competing for the last seat and nearly exhausted capacity.

## API quick reference

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/health` | Public | Health check |
| POST | `/auth/register` | Public | Register passenger |
| POST | `/auth/token` | Public | Login; returns JWT |
| GET | `/auth/me` | Passenger/admin | Current account |
| GET | `/stations` | Public | List stations |
| GET | `/stations/{station_id}` | Public | Get one station |
| POST | `/stations` | Admin | Add station |
| PATCH | `/stations/{station_id}` | Admin | Update station |
| DELETE | `/stations/{station_id}` | Admin | Delete station when no train uses it |
| POST | `/trains` | Admin | Add train |
| GET | `/trains/{train_id}` | Public | Get train details |
| PATCH | `/trains/{train_id}` | Admin | Update train details/active status |
| DELETE | `/trains/{train_id}` | Admin | Delete train without booking history |
| GET | `/trains/search?source={id}&destination={id}&travel_date=YYYY-MM-DD` | Public | Search trains and current available seats |
| POST | `/bookings` | Passenger/admin | Book seats for the authenticated user |
| GET | `/bookings` | Passenger/admin | List own bookings |
| GET | `/bookings/{pnr}` | Owner/admin | View one booking |
| POST | `/bookings/{pnr}/cancel` | Owner/admin | Cancel and release seats |

Passenger requests cannot set roles. Admin endpoints use a database role lookup on every request. Authentication errors return 401, role/ownership violations 403, missing resources 404, conflicting duplicates/seat inventory 409, and validation errors 422.

## Swagger demo sequence

1. Start the server, open `/docs`, and show `/health`.
2. Use `POST /auth/token` with the local admin credentials; copy only the returned access token into Swagger's **Authorize** dialog (`Bearer <token>`).
3. Add two stations with `POST /stations`, then create a train with those station IDs using `POST /trains`.
4. In a second Swagger window/session, register a passenger at `/auth/register`, log in at `/auth/token`, and authorize with that passenger token.
5. Search using the station IDs; show `available_seats`.
6. Book one seat with `POST /bookings`; note the returned PNR. Search again to show availability decreased.
7. Retrieve the PNR, then cancel it. Search once more to show the seat was released.
8. If demonstrating access protection, try an admin-only endpoint as the passenger and a different passenger’s booking: expect 403.

## CRC screenshot checklist

Capture your own screenshots from the running local app; do not stage credentials, `.env`, bearer tokens, or private passenger data.

- [ ] `/docs` showing grouped endpoints and the RailConnect title.
- [ ] Successful station and train creation as admin.
- [ ] Search result showing train details and available seats.
- [ ] Successful booking response with PNR (use demo data only).
- [ ] Cancellation response and restored availability.
- [ ] 401/403 access control response.
- [ ] Terminal showing the test summary (no secrets in shell history/output).

## Presentation script (about 3 minutes)

“RailConnect is a railway booking backend built using FastAPI, SQLModel, and SQLite. Passengers create accounts and log in to receive short-lived JWT access tokens. Passwords are stored as Argon2 hashes, and public registration always assigns the passenger role. An administrator is provisioned locally through environment configuration and manages stations and trains. A passenger searches a route and books seats; the system generates a unique PNR and calculates the fare. Booking and cancellation update inventory inside an SQLite `BEGIN IMMEDIATE` transaction so concurrent requests cannot sell the same final seats. Users can see and cancel their own bookings, while administrators can inspect any booking. The API documents its inputs and responses in Swagger. I verified authentication, permissions, booking ownership, cancellation, seat release, and concurrent booking through pytest. This is an educational single-database project; payments, production scale, and deployment hardening are future work.”

## Viva preparation

1. **Why FastAPI?** Type-based request validation, generated OpenAPI docs, and concise dependency injection.
2. **What does SQLModel provide?** Pydantic-compatible models plus SQLAlchemy-backed relational persistence.
3. **Why hash passwords?** A database leak should not disclose reusable plaintext credentials; Argon2 is intentionally costly to brute-force.
4. **What is a JWT?** A signed token carrying claims such as a subject and expiry; the signature is verified before accepting it.
5. **Why does the API look up the user on each request?** It checks current account state and role instead of trusting a stale role claim in the token.
6. **How are admin accounts protected?** Registration is always passenger-only; the configured local initializer provisions the admin from private environment variables.
7. **What is a PNR?** A unique booking reference enforced by random generation and a database unique constraint.
8. **How is overbooking prevented?** The SQLite write lock is acquired before reading confirmed seats and creating a booking; competing writers serialize and recheck availability.
9. **What does a transaction guarantee here?** The booking write either completes together or is rolled back, preventing partial inventory changes.
10. **How does cancellation affect availability?** The booking status changes to cancelled, and search sums only confirmed bookings.
11. **What is authorization vs authentication?** Authentication identifies the caller; authorization checks whether their role/ownership permits an action.
12. **Why not expose ORM models directly?** Response/request schemas give control over what clients may submit and see.
13. **Why SQLite?** It is easy to set up for a college demo; it is not the best fit for high write concurrency across many application servers.
14. **What is a 409?** A conflict with current state, such as a duplicate unique value or insufficient seats.
15. **What would you add next?** Migrations, refresh/revocation strategy, rate limiting, audit logging, payments, and a server database after requirements review.

## GitHub safety checklist

- [ ] Verify `.env`, SQLite databases, `.venv`, and screenshots containing credentials are ignored.
- [ ] Keep only dummy credentials in `.env.example`; rotate any real secret accidentally exposed.
- [ ] Run `git status --short` and inspect every staged file before committing.
- [ ] Scan the diff for API keys, passwords, personal data, and machine-specific paths.
- [ ] Add a license only if you have selected and understand its terms.
- [ ] Create the remote repository privately first if you need to review visibility/settings.
- [ ] Push only after personally confirming the destination, branch, and repository visibility.

## Project structure

```text
app/                 API, models, schemas, database, auth and security
scripts/init_admin.py
 tests/               API and concurrency tests
requirements.txt
requirements-dev.txt
.env.example
README.md
```

## Screenshots

### Passenger registration

![Passenger registration workflow](screenshots/01-register.png)

### Passenger login

![Passenger login and token response](screenshots/02-login.png)

### Unauthorized request

![Unauthorized request returning 401](screenshots/03-unauthorized.png)

### Admin station creation

![Admin creates a station](screenshots/04-admin-station.png)

### Admin train creation

![Admin creates a train](screenshots/05-admin-train.png)

### Train search

![Train search results](screenshots/06-train-search.png)

### Booking submission

![Booking request and PNR response](screenshots/07.1-booking-pnr.png)

### Booking confirmation

![Booking confirmation with PNR](screenshots/07.2-booking-pnr.png)

### Booking cancellation

![Booking cancellation response](screenshots/08-cancellation.png)

### Test results

![Automated test results](screenshots/09-tests.png)

### Booking history

![Passenger booking history](screenshots/10-booking-history.png)

### Forgot password

![Forgot password request](screenshots/11-forgot-password.png)

### Password reset

![Password reset workflow](screenshots/12-reset-password.png)

Last documentation update: December 2026
