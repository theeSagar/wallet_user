# Design Notes

## 1. Session state diagram

```mermaid
stateDiagram-v2
    [*] --> unassigned : user creates session
    unassigned --> assigned : user assigns provider
    assigned --> accepted_by_provider : provider accepts
    accepted_by_provider --> in_progress : user starts (needs 5 x per-minute cost)
    in_progress --> completed : user ends
    in_progress --> completed : provider ends
    in_progress --> completed : system ends (Insufficient Balance)
    unassigned --> cancelled : user / provider cancels
    assigned --> cancelled : user / provider cancels
    accepted_by_provider --> cancelled : user / provider cancels
    completed --> [*]
    cancelled --> [*]
```

Any move that is not drawn above returns **HTTP 400** with a message such as
`Cannot move session from 'unassigned' to 'completed'.`

## 2. ER diagram

```mermaid
erDiagram
    USER ||--o| WALLET : has
    USER ||--o{ RECHARGE_TRANSACTION : makes
    USER ||--o{ CONSULTATION_SESSION : "books (as user)"
    USER ||--o{ CONSULTATION_SESSION : "serves (as provider)"

    USER {
        int id PK
        string username
        string role "USER or PROVIDER"
        decimal per_minute_rate "providers only"
    }
    WALLET {
        int id PK
        int user_id FK "unique"
        decimal balance "CHECK balance >= 0"
        datetime updated_at
    }
    RECHARGE_TRANSACTION {
        int id PK
        int user_id FK
        decimal amount
        uuid reference "unique"
        string status "pending / success / failed"
    }
    CONSULTATION_SESSION {
        int id PK
        int user_id FK
        int provider_id FK
        string status
        decimal per_minute_cost "fixed at start"
        datetime started_at
        datetime ended_at
        int billed_minutes
        decimal total_billed
        int talk_time_seconds
        string ended_by "user / provider / system"
        string end_reason
    }
```

## 3. Important implementation decisions

1. **Money is `Decimal`, never `float`.** All amounts use `DecimalField(decimal_places=2)`.
2. **Row locks for every money or state change.** Each service function runs inside
   `transaction.atomic()` and reads the session/wallet with `select_for_update()`.
   Two requests at the same time for the same wallet or session wait for each other
   instead of both reading an old balance.
3. **State machine is one dictionary.** `ConsultationSession.ALLOWED_TRANSITIONS` lists the
   allowed next states. Every change goes through `_change_status()`, which raises
   `InvalidAction` (HTTP 400) for anything else.
4. **Recharge callback is idempotent.** The recharge row is locked and the wallet is credited
   only while the recharge is still `pending`. A repeated callback finds `success`
   and changes nothing (still returns 200, so the gateway stops retrying).
5. **Billing counts finished minutes.** `finished_minutes = (now - started_at) // 60`.
   `billed_minutes` stores how many are already paid, so the loop only charges the
   difference. Calling billing twice for the same minute charges nothing the second time.
   A partly used last minute is not charged.
6. **Per-minute cost is copied at start.** `per_minute_cost` is taken from the provider's rate
   when the session starts. Later changes to the provider's rate do not affect it.
7. **Insufficient balance has two checks.**
   - While charging finished minutes: if a minute cannot be paid, the session ends at once
     (this covers billing that ran late).
   - After charging: if the remaining balance cannot pay the *next* minute, the session ends
     now, so the user never talks for a minute they cannot pay for.
   In both cases `ended_by = system`, `end_reason = "Insufficient Balance"`, nothing more is
   deducted, and `billed_minutes` / `talk_time_seconds` are saved.
8. **Wallet can never be negative.** The code checks before every deduction, and the database
   has a `CHECK (balance >= 0)` constraint as a second safety net.
9. **Only one in-progress session per user.** Checked in `start_session()` (while the wallet row is
   locked) and backed by a partial unique constraint in PostgreSQL.
10. **How billing is triggered.** `POST /api/sessions/<id>/bill/` bills one session, and
    `python manage.py bill_active_sessions` bills all running sessions (run every minute with cron).
    No Celery or background worker, as allowed by the assignment.
11. **Authentication.** DRF Token authentication. The `role` field on the custom `User` model
    decides USER vs PROVIDER permissions.
12. **Mock webhook is open.** `/api/wallet/recharge/callback/` needs no login because a payment
    gateway has no user token. A real gateway integration would verify its signature here.
13. **Tests do not wait in real time.** They move `started_at` into the past to simulate minutes passing.
