"""Entry point for background processes: `celery -A app.worker worker` or `... beat`.

Run any number of workers, but only one scheduler (beat).
"""

from typing import Any

from celery.signals import setup_logging, task_postrun, task_prerun

from app.core.config import WorkerSettings
from app.core.logging import configure_logging, log_context
from app.infrastructure.celery_app import build_celery

settings = WorkerSettings()
celery = build_celery(settings)
celery.set_default()
for module in ("expiry", "cleanup"):
    celery.autodiscover_tasks(["app.tasks"], related_name=module, force=True)


@setup_logging.connect
def use_json_logs(**_: Any) -> None:
    """Having this handler also stops Celery from setting up its own format."""
    configure_logging(settings.log_level)


@task_prerun.connect
def start_log_context(task_id: str, task: Any, **_: Any) -> None:
    context: dict[str, object] = {"task": task.name, "task_id": task_id}
    request_id = getattr(task.request, "request_id", None)
    if request_id:
        context["request_id"] = request_id
    log_context.set(context)


@task_postrun.connect
def end_log_context(**_: Any) -> None:
    log_context.set(None)
