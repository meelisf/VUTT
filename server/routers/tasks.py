"""Ülesannete API (#957, ADR 0095). Õigused ja nähtavus otsustab `server/tasks.py`."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from starlette.concurrency import run_in_threadpool

from ..deps import get_json_data, get_user
from .. import tasks

router = APIRouter()


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except tasks.TaskError as e:
        raise HTTPException(status_code=e.status, detail=str(e))


@router.get("/tasks")
def tasks_list(closed: bool = False, person_id: Optional[str] = None, work_id: Optional[str] = None,
               user=Depends(get_user)):
    return {"tasks": _call(tasks.list_tasks, user, closed, person_id, work_id),
            "can_add": tasks.can_add_to(user, person_id, work_id)}


@router.get("/tasks/counts")
def tasks_counts(user=Depends(get_user)):
    return _call(tasks.counts, user)


@router.get("/tasks/{task_id}")
def tasks_get(task_id: str, user=Depends(get_user)):
    return _call(tasks.get_task, task_id, user)


@router.post("/tasks")
async def tasks_create(data: dict = Depends(get_json_data), user=Depends(get_user)):
    return await run_in_threadpool(_call, tasks.create_task, user, data)


@router.patch("/tasks/{task_id}")
async def tasks_update(task_id: str, data: dict = Depends(get_json_data), user=Depends(get_user)):
    return await run_in_threadpool(_call, tasks.update_task, task_id, user, data)


@router.post("/tasks/{task_id}/claim")
def tasks_claim(task_id: str, user=Depends(get_user)):
    return _call(tasks.claim_task, task_id, user)


@router.post("/tasks/{task_id}/release")
def tasks_release(task_id: str, user=Depends(get_user)):
    return _call(tasks.release_task, task_id, user)


@router.post("/tasks/{task_id}/close")
async def tasks_close(task_id: str, data: dict = Depends(get_json_data), user=Depends(get_user)):
    return await run_in_threadpool(_call, tasks.close_task, task_id, user, data.get("status"), data.get("reason"))


@router.post("/tasks/{task_id}/reopen")
def tasks_reopen(task_id: str, user=Depends(get_user)):
    return _call(tasks.reopen_task, task_id, user)


@router.delete("/tasks/{task_id}")
def tasks_delete(task_id: str, user=Depends(get_user)):
    _call(tasks.delete_task, task_id, user)
    return {"status": "success"}
