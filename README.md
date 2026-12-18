# SlotFlow

A concurrency-safe slot booking platform. Customers find a venue resource, hold a time slot while they pay, and manage their bookings. Venue owners manage their own venues and resources.

> **Status:** the application works end to end on a local computer: customers can find a venue, hold a time, pay in Razorpay test mode and cancel, owners manage their venues, and administrators have an overview. It is not deployed yet. The design below describes the intended product.

## Design goals

- **No double booking.** Each hold is created in one PostgreSQL transaction that locks the slot row, with a partial unique index as a final guard.
- **Safe retries.** Idempotency keys are stored in PostgreSQL, so retrying a request does not create a second booking.
- **Reliable expiry.** Holds expire through a background task, a periodic sweep, and a check whenever a new hold is created.
- **Verified payments.** A paid booking is confirmed only by a signature-verified, deduplicated Razorpay webhook. The project uses Razorpay test mode only.
- **Redis is optional for correctness.** It serves as a cache and task queue, and PostgreSQL decides every booking.

## Planned stack

| Area | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python, FastAPI, SQLAlchemy, Alembic |
| Database | PostgreSQL |
| Cache and task queue | Redis |
| Background jobs | Celery |
| Payments | Razorpay (test mode) |
| Local development | Docker Compose |
| Deployment target | AWS: S3, CloudFront, ECS Fargate, RDS, ElastiCache |

The application is a modular monolith: one backend codebase, with the API and the worker running as separate processes.

## Roadmap

- [x] Project foundation
- [x] Accounts and roles
- [x] Venues, resources and availability
- [x] Booking engine and concurrency tests
- [x] Caching and hold expiry
- [x] Razorpay test payments
- [x] Complete frontend
- [x] Testing and hardening
- [x] AWS infrastructure as code (nothing created yet)
- [ ] AWS deployment
- [ ] CI/CD and monitoring

## Local setup

You need Git and Docker with Docker Compose. Python and Node run inside containers, so you do not need to install them.

1. Clone the repository and open its folder.
2. Copy the example settings. They are local placeholders, not real credentials.

   ```
   cp .env.example .env
   ```

3. Start everything. The first run downloads images and can take several minutes.

   ```
   docker compose up --build -d --wait
   ```

4. Apply the database migrations.

   ```
   docker compose exec api alembic upgrade head
   ```

| Service | Address |
|---|---|
| Frontend | http://localhost:5173 |
| API documentation | http://localhost:8000/docs |
| API health | http://localhost:8000/api/v1/health |
| API and database health | http://localhost:8000/api/v1/health/ready |
| PostgreSQL | localhost:5432 |
| Redis | localhost:6379 |

The ports accept connections only from your own computer. If one is already in use, change it in `.env`.

`docker compose down` stops everything and keeps the database. Adding `-v` also deletes the database.

## Accounts and roles

Anyone can register, and every new account is a customer. To make a registered user a venue owner or an administrator, run this on the server:

```
docker compose exec api python -m app.cli set-role person@example.com owner
```

The roles are `customer`, `owner` and `admin`. A change applies to existing logins immediately.

**Login security:** the access token is kept in an `HttpOnly` cookie that page scripts cannot read, and it lasts 60 minutes. Requests that change something must also send the header `X-SlotFlow-Request: 1`, which other websites cannot do. For the cookie to work once deployed, the frontend and the API must share a site.

## Venues and time slots

After logging in, a venue owner opens **Your venues**, adds a venue, adds something to book (a court, room or desk) and sets its weekly opening hours. Customers can browse without an account.

- Opening hours are in the venue's time zone. Slots are stored as exact UTC times and keep their full length when clocks change.
- Customers see slots from today up to 30 days ahead. New days are created the first time someone looks at them.
- PostgreSQL refuses overlapping slots for the same resource.
- Prices are whole numbers of paise. Capacity is only information, because one booking takes the whole slot.
- Venues and resources are hidden instead of deleted, so booking records stay intact.

On the venue's page, owners also see its upcoming and past bookings.

## Pages

| Address | For |
|---|---|
| `/`, `/venues/:venueId`, `/resources/:resourceId` | Everyone. Holding a time needs a login. |
| `/login`, `/register` | Everyone |
| `/checkout/:bookingId`, `/my-bookings` | The customer who made the booking |
| `/owner/dashboard` and the pages below it | Owners, for their own venues, and administrators |
| `/admin` | Administrators: users, all venues, and payments that need a person |

- The frontend hides what a user cannot do, but only the API enforces it.
- Free times refresh every 30 seconds while the page is visible.
- Each attempt to hold a time has its own idempotency key. After a lost answer, trying again repeats that attempt, so it cannot create two holds.
- The checkout page shows "confirmed" only when the server says so, after Razorpay's webhook.

## Bookings

The pages use these API endpoints. All of them need a login, and the interactive API docs describe them in full.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/bookings/holds` | Hold a slot. Needs an `Idempotency-Key` header with a new random value for each attempt. |
| `GET /api/v1/bookings/me` | Your bookings, newest first |
| `GET /api/v1/bookings/{id}` | One booking, for its customer, the venue's owner or an admin |
| `POST /api/v1/bookings/{id}/cancel` | Cancel a confirmed booking before it starts |

- A hold lasts 5 minutes, or until the slot starts if that is sooner. After that someone else can hold the slot at once, even if nothing has updated the database row.
- Sending the same key and slot again returns the original answer, including a refusal. Using a key for another slot returns 409.
- If the schedule changes, booked slots stay and new slots are fitted around them.
- The API works on as many requests at once as it has database connections (`DB_POOL_SIZE` plus `DB_MAX_OVERFLOW`). Further requests wait their turn.

`tests/integration/test_booking_concurrency.py` sends 100 simultaneous requests for one slot to real PostgreSQL. Exactly one succeeds and 99 get a 409.

## Payments

Payments use Razorpay **test mode** only. No real money moves, and the API refuses to start with a live key. Payments stay off until you set these in `.env`:

| Variable | Value |
|---|---|
| `RAZORPAY_KEY_ID` | The test key id from the Razorpay Dashboard. It starts with `rzp_test_`. |
| `RAZORPAY_KEY_SECRET` | The secret that belongs to that key |
| `RAZORPAY_WEBHOOK_SECRET` | A long random value that you choose and also enter for the webhook. It must differ from the key secret. |

Then run `docker compose up -d`. In the Dashboard, in test mode:

1. Add a webhook for the events `payment.captured` and `order.paid`. Its address is your public API address followed by `/api/v1/payments/webhooks/razorpay`. Razorpay cannot reach `localhost`, so local testing needs a tunnel.
2. Keep automatic payment capture on. A payment that is only authorized does not confirm a booking.

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/bookings/{id}/payment` | Create the Razorpay order for your own hold, and get the public fields that Checkout needs |
| `GET /api/v1/bookings/{id}/payment` | The state of the payment |
| `POST /api/v1/payments/webhooks/razorpay` | For Razorpay only |

- **Only the webhook confirms a booking.** Its signature is checked over the exact bytes received before anything is read. What the browser reports after Checkout is never proof, and closing the browser loses nothing.
- **Repeats are safe.** Asking for an order again returns the same one. Each webhook event is stored once and takes effect once. If processing fails, Razorpay's next delivery finishes it.
- **Late payments.** A payment that arrives after the hold ended never confirms the booking or takes the slot. It is recorded as `needs_review`, and so is a payment with a different amount.
- **Refunds are manual.** The app never refunds by itself, also not when a paid booking is cancelled. Use the Razorpay Dashboard.

Administrators see the payments that a person has to look at under `/admin`. The same list from the command line:

```
docker compose exec db psql -U slotflow -d slotflow -c "SELECT received_at, outcome, provider_payment_id, provider_order_id, amount_paise FROM payment_events WHERE outcome IN ('late_payment', 'amount_mismatch', 'booking_mismatch', 'extra_payment', 'unknown_order') ORDER BY received_at"
```

Payment tests use a stand-in for Razorpay, so they need no keys and no network.

## Caching and background work

- **Availability cache.** The free slots of each resource and day are kept in Redis for 20 seconds (`AVAILABILITY_CACHE_SECONDS`). Holds, expiry, cancellation and schedule changes remove the affected days after they are saved. The list can therefore be a few seconds old, but creating a hold always checks PostgreSQL.
- **Hold expiry.** Three things end an overdue hold: a task timed for the moment it ends, a sweep every 60 seconds, and the next person who tries to hold the slot. Any one of them is enough.
- **Redis outage.** Booking and browsing continue from PostgreSQL. After a failure, the API leaves Redis alone for 5 seconds before it tries again.
- **One scheduler.** Run as many workers as you like, but only one `scheduler`. Docker Compose refuses to start a second one.

The worker and scheduler do not reload code by themselves. After changing it, run `docker compose restart worker scheduler`. To see what they do, run `docker compose logs -f worker scheduler`.

## Operations

| Topic | Behaviour |
|---|---|
| Logs | One JSON object per line. Every answer has an `X-Request-ID` header. Search the logs for that value to see the request and the background work it caused. |
| Limits | Per 5 minutes: 10 logins for one account from one address, 100 logins from one address, 20 holds per customer. Per hour: 30 registrations from one address. Beyond that the API answers 429 with `Retry-After`. |
| Database timeouts | 5 seconds for a lock and 15 for a query, then a 503 that is safe to try again |
| Request size | At most 256 KB |
| Old data | Idempotency records are deleted after 7 days |
| Shutdown | On `SIGTERM`, running requests get 20 seconds to finish, and the worker finishes its current tasks |
| Changing the signing key | Set `JWT_PREVIOUS_SECRET` to the old key for an hour, so that nobody is logged out |
| Behind a proxy | Set `CLIENT_ADDRESS_HEADER` to the header with the customer's address, such as `CloudFront-Viewer-Address`. Otherwise all customers share one limit. Only do this when nobody can reach the API without the proxy. |

### The deployable image

`docker build --target runtime backend` builds one image for four commands:

| Process | Command |
|---|---|
| API | the default |
| Worker | `celery --quiet -A app.worker worker` |
| Scheduler, exactly one | `celery --quiet -A app.worker beat --schedule /tmp/celerybeat-schedule --pidfile=` |
| Migrations | `alembic upgrade head` |

It does not run as root, works with a read-only file system, contains no package installer, and refuses the example signing key. `docker-compose.runtime.yml` runs it that way, with its own database. Needs Bash (Git Bash on Windows):

```
scripts/check-runtime.sh
```

This also sends 100 simultaneous requests for one slot over HTTP, five times, and stops the API while a request is running.

## AWS setup

`infra/` describes the whole deployment in Terraform. **Nothing has been created yet.**

```mermaid
flowchart TB
  browser([Browser])
  razorpay([Razorpay, test mode])
  github([GitHub Actions])
  subgraph aws [AWS account, one region]
    cf[CloudFront]
    s3[(S3 website files, private)]
    services[ECR images, Secrets Manager, CloudWatch]
    subgraph vpc [VPC 10.20.0.0/16, two zones]
      subgraph public [Public subnets]
        alb[Load balancer]
        nat[NAT gateway, zone a]
      end
      subgraph app [App subnets, no public addresses]
        api[API task]
        worker[Worker and scheduler task]
      end
      subgraph data [Data subnets, no internet route]
        db[(PostgreSQL 18)]
        redis[(Redis 7.1)]
      end
    end
  end
  browser -- HTTPS --> cf
  razorpay -- webhook --> cf
  cf -- "/api/*" --> alb
  cf -- everything else --> s3
  alb -- 8000 --> api
  api -- 5432 --> db
  api -- 6379 --> redis
  worker -- 5432 --> db
  worker -- 6379 --> redis
  api -- 443 --> nat
  worker -- 443 --> nat
  nat --> razorpay
  nat --> services
  github -- short-lived login --> services
```

- **One address.** CloudFront serves the website from a private bucket and passes `/api/*` to the load balancer, so the login cookie works without CORS. The load balancer refuses everyone except this site's CloudFront.
- **Private data.** Tasks, PostgreSQL and Redis have no public addresses. The data subnets have no route to the internet.
- **Passwords.** Terraform generates them into Secrets Manager without keeping them in its state. The running app has no AWS permissions at all, and the worker cannot read the login signing key or the Razorpay keys.
- **Deployments.** GitHub Actions gets a short-lived login, only for this repository's `production` environment.
- **Small on purpose.** One API task, one worker task, and one copy of the database, Redis and the NAT gateway. If their zone or one of them fails, the site is down until it recovers. This is not a highly available setup.
- **It costs money all the time once created,** mostly for the NAT gateway, load balancer, database, Redis, tasks and public addresses.

Check it without an AWS account. This never creates anything:

```
docker run --rm -v "${PWD}:/w" -w /w/infra hashicorp/terraform:1.17.3 init -backend=false
docker run --rm -v "${PWD}:/w" -w /w/infra hashicorp/terraform:1.17.3 test
```

## Performance

`scripts/load-test.sh` measures reading free times. Results of 2026-12-18 from one laptop (Intel Core i7-14650HX, Docker Desktop), with one API process limited to 1 CPU, 200 resources, 97,600 slots and 29,606 bookings. Each number is the range over three runs of 40 seconds. No request failed.

| | Without cache | With cache |
|---|---|---|
| **100 requests per second** | | |
| p50 | 6.8 to 7.1 ms | 6.9 to 7.1 ms |
| p95 | 13 to 316 ms | 13 to 387 ms |
| p99 | 215 to 504 ms | 204 to 473 ms |
| **50 users without pauses** | | |
| Requests per second | 114 to 119 | 113 to 115 |
| p50 | 411 to 419 ms | 421 to 427 ms |
| p95 | 485 to 585 ms | 506 to 541 ms |
| p99 | 641 to 736 ms | 665 to 716 ms |

The cache made no measurable difference in this test, because the processor time of the API was the limit and the database queries are cheap. 100 requests per second is already close to what one process can do, which explains the slow p99. More API processes are the way to serve more people. This says nothing yet about AWS.

## Known limits

- No payment has been made with real Razorpay test keys yet. All payment tests use a stand-in.
- Refunds are manual.
- Debian has not fixed some high-severity problems in system tools of the base image, such as `mount` and `ncurses`. The app does not use them. GitHub Actions fails when a high or critical problem with an available fix appears.

## Checks

Run these while the services are up. The integration tests recreate their own `slotflow_test` databases and leave development data alone.

```
docker compose exec api ruff check .
docker compose exec api ruff format --check .
docker compose exec api mypy
docker compose exec api pytest
docker compose exec frontend npm run lint
docker compose exec frontend npm run typecheck
docker compose exec frontend npm test
docker compose exec frontend npm run build
```

Browser tests run the whole application in separate containers with an empty database and a stand-in for Razorpay. They cover booking, payment, roles, page reloads, keyboard use, accessibility rules, and widths of 375, 768 and 1440 pixels. The first run downloads the browsers, which is large.

```
docker compose -f docker-compose.e2e.yml run --build --rm playwright
docker compose -f docker-compose.e2e.yml down
```

GitHub Actions runs the same checks on every `phase-*` branch and pull request.

## Updating dependencies

**Backend:** edit `backend/pyproject.toml`, then regenerate both lockfiles from the `backend` folder with Python 3.13 on Linux and `pip-tools`:

```
pip-compile --generate-hashes --strip-extras --allow-unsafe -o requirements.lock pyproject.toml
pip-compile --generate-hashes --strip-extras --allow-unsafe --extra dev -c requirements.lock -o requirements-dev.lock pyproject.toml
```

**Frontend:** run `npm install <package>` in the `frontend` folder with Node 24.

Afterwards, rebuild with `docker compose up --build -d -V`. The `-V` option refreshes the frontend's installed packages.

## Project layout

| Folder | Contents |
|---|---|
| `backend/app/api` | HTTP routes |
| `backend/app/core` | Settings, logging, security and error handling |
| `backend/app/domain` | Roles, access, opening hours and other business rules |
| `backend/app/services` | Use cases and transactions |
| `backend/app/repositories` | Database queries |
| `backend/app/infrastructure` | Database connection and tables, Redis cache and Celery setup |
| `backend/app/tasks` | Background tasks |
| `backend/app/migrations` | Alembic migrations |
| `backend/tests` | Unit and integration tests |
| `frontend/src` | React application |
| `frontend/e2e` | Browser tests |
| `infra` | AWS setup in Terraform |
| `scripts` | Check of the deployable image, and load test |
