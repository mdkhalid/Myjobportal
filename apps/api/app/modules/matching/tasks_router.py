from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import TaskRun, User
from app.db.session import get_db
from app.modules.users.router import get_current_user_obj

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/{task_id}")
async def get_task_endpoint(
    task_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user_obj),
) -> dict[str, object]:
    _ = current_user
    task = await db.get(TaskRun, task_id)
    if task is None:
        raise ApiError(404, "NOT_FOUND", "Task not found.")
    status = task.status.value if hasattr(task.status, "value") else str(task.status)
    return {
        "id": str(task.id),
        "name": task.task_name,
        "status": status,
        "progress": 100 if status == "succeeded" else 0,
        "stage": status,
        "error": task.error,
    }
