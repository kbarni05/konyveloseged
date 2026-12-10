from datetime import date, datetime
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import get_current_user
from app.models import Client, TaskItem, User

router = APIRouter(prefix="/api/tasks", tags=["Feladatok és Határidők"])


class TaskCreate(BaseModel):
    client_id: int
    title: str = Field(..., min_length=2, max_length=255)
    description: Optional[str] = None
    category: Literal["afa", "bankkivonat", "ber", "hianypotlas", "eves_zaras", "egyeb"] = "hianypotlas"
    due_date: Optional[date] = None
    priority: Literal["low", "normal", "high"] = "normal"
    visible_to_client: bool = True


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[Literal["afa", "bankkivonat", "ber", "hianypotlas", "eves_zaras", "egyeb"]] = None
    due_date: Optional[date] = None
    priority: Optional[Literal["low", "normal", "high"]] = None
    status: Optional[Literal["open", "in_progress", "done"]] = None
    visible_to_client: Optional[bool] = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    client_id: int
    client_name: Optional[str] = None
    title: str
    description: Optional[str] = None
    category: str
    due_date: Optional[date] = None
    priority: str
    status: str
    visible_to_client: bool
    created_at: datetime


def task_to_out(t: TaskItem) -> TaskOut:
    return TaskOut(
        id=t.id,
        client_id=t.client_id,
        client_name=t.client.name if t.client else None,
        title=t.title,
        description=t.description,
        category=t.category,
        due_date=t.due_date,
        priority=t.priority,
        status=t.status,
        visible_to_client=t.visible_to_client,
        created_at=t.created_at,
    )


@router.get("", response_model=list[TaskOut])
def list_tasks(
    client_id: Optional[int] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(TaskItem)
    if client_id is not None:
        q = q.filter(TaskItem.client_id == client_id)
    if status_filter in ("open", "in_progress", "done"):
        q = q.filter(TaskItem.status == status_filter)
    tasks = q.order_by(TaskItem.due_date.asc().nullslast(), TaskItem.id.desc()).all()
    return [task_to_out(t) for t in tasks]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: TaskCreate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    client = db.query(Client).filter(Client.id == payload.client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Ügyfél nem található.")
    t = TaskItem(**payload.model_dump())
    db.add(t)
    db.commit()
    db.refresh(t)
    return task_to_out(t)


@router.put("/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    t = db.query(TaskItem).filter(TaskItem.id == task_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Feladat nem található.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    db.commit()
    db.refresh(t)
    return task_to_out(t)


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(
    task_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    t = db.query(TaskItem).filter(TaskItem.id == task_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Feladat nem található.")
    db.delete(t)
    db.commit()
