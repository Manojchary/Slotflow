"""Entry point for background processes: `celery -A app.worker worker` or `... beat`.

Run any number of workers, but only one scheduler (beat).
"""

from app.core.config import WorkerSettings
from app.infrastructure.celery_app import build_celery

celery = build_celery(WorkerSettings())
celery.set_default()
celery.autodiscover_tasks(["app.tasks"], related_name="expiry", force=True)
