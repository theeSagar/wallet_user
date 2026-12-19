# Wallet-Based Per-Minute Session Billing (Django + DRF + PostgreSQL)

Backend for paid 1:1 consultation sessions: a prepaid wallet, a mock recharge with an
idempotent callback, a session state machine and per-minute billing that ends the
session automatically when the wallet runs out.

## Tech stack

- Python 3.11+
- Django 5.2, Django REST Framework (simple `APIView` classes)
- PostgreSQL
- DRF Token authentication (roles: `USER`, `PROVIDER`)

## Project structure

```
config/          settings and root urls
accounts/        custom User (role, per_minute_rate), register / login / providers
wallet/          Wallet, RechargeTransaction, recharge + callback APIs
consultations/   ConsultationSession, state machine, billing (services.py), APIs, cron command
docs/DESIGN.md   state diagram, ER diagram, implementation decisions
```

## Setup

```bash
git clone <repo-url>
cd wallet_billing
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

Create the database (run in `psql` as the postgres superuser):

```sql
CREATE USER wallet_user WITH PASSWORD 'wallet_pass' CREATEDB;
CREATE DATABASE wallet_billing OWNER wallet_user;
```

`CREATEDB` is needed because Django creates a separate test database when tests run.

Database settings are read from environment variables (defaults in brackets):
`DB_NAME` (wallet_billing), `DB_USER` (wallet_user), `DB_PASSWORD` (wallet_pass),
`DB_HOST` (localhost), `DB_PORT` (5432).

```bash
python manage.py migrate
python manage.py runserver
```

## Run the tests

```bash
python manage.py test -v 2
```

| Required scenario | Test |
|---|---|
| 1. Insufficient balance to start | `consultations.tests.RequiredScenarioTests.test_cannot_start_session_with_less_than_5_minutes_balance` |
| 2. Happy path | `consultations.tests.RequiredScenarioTests.test_happy_path` |
| 3. Balance runs out | `consultations.tests.RequiredScenarioTests.test_session_auto_ends_when_balance_runs_out` |
| 4. Invalid transition returns 400 | `consultations.tests.RequiredScenarioTests.test_ending_session_before_start_returns_400` |
| 5. Duplicate recharge callback | `wallet.tests.WalletTests.test_duplicate_success_callback_credits_wallet_only_once` |
| 6. Duplicate billing | `consultations.tests.RequiredScenarioTests.test_duplicate_billing_does_not_charge_twice` |

## API endpoints

All endpoints except register, login and the recharge callback need the header
`Authorization: Token <token>`.

| Method | URL | Who | Purpose |
|---|---|---|---|
| POST | `/api/accounts/register/` | anyone | Register (`username`, `password`, `role`, `per_minute_rate` for providers) |
| POST | `/api/accounts/login/` | anyone | Get token |
| GET | `/api/accounts/providers/` | logged in | List providers |
| GET | `/api/wallet/` | USER | View balance |
| POST | `/api/wallet/recharge/` | USER | Start mock recharge (`amount`) |
| POST | `/api/wallet/recharge/callback/` | gateway (no auth) | Mock webhook (`reference`, `status`) |
| GET / POST | `/api/sessions/` | USER / both | List my sessions / create a session |
| GET | `/api/sessions/<id>/` | owner | Session detail |
| POST | `/api/sessions/<id>/assign/` | USER | Assign a provider (`provider_id`) |
| POST | `/api/sessions/<id>/accept/` | PROVIDER | Accept |
| POST | `/api/sessions/<id>/start/` | USER | Start (needs 5 x per-minute cost) |
| POST | `/api/sessions/<id>/bill/` | owner | Bill finished minutes |
| POST | `/api/sessions/<id>/end/` | USER or PROVIDER | End |
| POST | `/api/sessions/<id>/cancel/` | USER or PROVIDER | Cancel before start |

## Periodic billing

```bash
python manage.py bill_active_sessions
```

Run it every minute with cron, for example:
`* * * * * cd /path/to/wallet_billing && venv/bin/python manage.py bill_active_sessions`

## Design

See [docs/DESIGN.md](docs/DESIGN.md) for the state diagram, the ER diagram and the
important implementation decisions.

## AI tool usage

AI tools were used while building this project: Claude (Anthropic) helped plan the
structure, draft code and tests, and write documentation. I reviewed, ran and tested all
the code, and I can explain every part of it.
