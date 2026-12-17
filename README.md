# SlotFlow

A concurrency-safe slot booking platform. Customers find a venue resource, hold a time slot while they pay, and manage their bookings. Venue owners manage their own venues and resources.

> **Status:** planning is complete and implementation has not started. Everything below describes the intended design. This README will be updated as each phase is built and tested.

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

- [ ] Project foundation
- [ ] Accounts and roles
- [ ] Venues, resources and availability
- [ ] Booking engine and concurrency tests
- [ ] Caching and hold expiry
- [ ] Razorpay test payments
- [ ] Complete frontend
- [ ] Testing and hardening
- [ ] AWS infrastructure and deployment
- [ ] CI/CD and monitoring

## Local setup

Setup instructions will be added with the project foundation.
