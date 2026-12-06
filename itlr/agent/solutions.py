"""Reference implementations used only when a learner explicitly asks for a solution.

These snippets are intentionally small. Submitting them still goes through the same
static rubric: a reference solution is never auto-marked as passed.
"""

from __future__ import annotations

SOLUTIONS: dict[str, str] = {
    "first-post-endpoint": '''\
from fastapi import FastAPI

app = FastAPI()


@app.post("/expenses")
def create_expense(expense: dict):
    # Bước đầu: trả lại dữ liệu đã nhận để kiểm tra endpoint.
    return {"id": 1, **expense}
''',
    "first-get-endpoint": '''\
from fastapi import FastAPI

app = FastAPI()
expenses: list[dict] = []


@app.post("/expenses")
def create_expense(expense: dict):
    item = {"id": len(expenses) + 1, **expense}
    expenses.append(item)
    return item


@app.get("/expenses")
def list_expenses():
    return expenses
''',
    "expense-schema": '''\
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()
expenses: list[dict] = []


class Expense(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)
    category: str = Field(default="khác", max_length=40)


@app.post("/expenses")
def create_expense(expense: Expense):
    item = {"id": len(expenses) + 1, **expense.model_dump()}
    expenses.append(item)
    return item
''',
    "http-errors": '''\
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI()
expenses: list[dict] = []


class Expense(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)
    category: str = Field(default="khác", max_length=40)


@app.post("/expenses")
def create_expense(expense: Expense):
    item = {"id": len(expenses) + 1, **expense.model_dump()}
    expenses.append(item)
    return item


@app.get("/expenses/{expense_id}")
def get_expense(expense_id: int):
    for item in expenses:
        if item["id"] == expense_id:
            return item
    raise HTTPException(status_code=404, detail="Không tìm thấy chi tiêu")


@app.post("/expenses/validate")
def validate_expense(expense: Expense):
    if not expense.title.strip():
        raise HTTPException(status_code=422, detail="Thiếu tiêu đề")
    return {"ok": True}
''',
    "sqlite-write": '''\
import sqlite3

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()


def connect():
    conn = sqlite3.connect("expenses.db")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS expenses ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, amount REAL, category TEXT)"
    )
    return conn


class Expense(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)
    category: str = Field(default="khác", max_length=40)


@app.post("/expenses")
def create_expense(expense: Expense):
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (title, amount, category) VALUES (?, ?, ?)",
            (expense.title, expense.amount, expense.category),
        )
        conn.commit()
        return {"id": cur.lastrowid, **expense.model_dump()}
    finally:
        conn.close()
''',
    "sqlite-read": '''\
import sqlite3

from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI()


def connect():
    conn = sqlite3.connect("expenses.db")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS expenses ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, amount REAL, category TEXT)"
    )
    return conn


class Expense(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0)
    category: str = Field(default="khác", max_length=40)


@app.post("/expenses")
def create_expense(expense: Expense):
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (title, amount, category) VALUES (?, ?, ?)",
            (expense.title, expense.amount, expense.category),
        )
        conn.commit()
        return {"id": cur.lastrowid, **expense.model_dump()}
    finally:
        conn.close()


@app.get("/expenses")
def list_expenses():
    conn = connect()
    try:
        rows = conn.execute("SELECT id, title, amount, category FROM expenses").fetchall()
        return [{"id": r[0], "title": r[1], "amount": r[2], "category": r[3]} for r in rows]
    finally:
        conn.close()
''',
    "api-key-guard": '''\
import os

from fastapi import Depends, FastAPI
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

app = FastAPI()
bearer = HTTPBearer(auto_error=False)


def require_key(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    expected = os.environ.get("ITLR_DEMO_API_KEY", "")
    if not expected or credentials is None or credentials.credentials != expected:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail="Unauthorized")


class Expense(BaseModel):
    title: str = Field(min_length=1)
    amount: float = Field(gt=0)
    category: str = Field(default="khác")


@app.post("/expenses", dependencies=[Depends(require_key)])
def create_expense(expense: Expense):
    return {"id": 1, **expense.model_dump()}
''',
    "auth-401": '''\
import os
import secrets

from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

app = FastAPI()
bearer = HTTPBearer(auto_error=False)


def require_key(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    expected = os.environ.get("ITLR_DEMO_API_KEY", "")
    if credentials is None or not expected:
        raise HTTPException(status_code=401, detail="Thiếu API key")
    if not secrets.compare_digest(credentials.credentials, expected):
        raise HTTPException(status_code=401, detail="API key không hợp lệ")
    return True


class Expense(BaseModel):
    title: str = Field(min_length=1)
    amount: float = Field(gt=0)
    category: str = Field(default="khác")


@app.post("/expenses", dependencies=[Depends(require_key)])
def create_expense(expense: Expense):
    return {"id": 1, **expense.model_dump()}
''',
    "endpoint-tests": '''\
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_create_expense():
    response = client.post("/expenses", json={"title": "Cà phê", "amount": 25000})
    assert response.status_code == 200
    assert response.json()["title"] == "Cà phê"


def test_missing_expense_returns_404():
    response = client.get("/expenses/9999")
    assert response.status_code == 404
''',
    "readme-run": '''\
# API quản lý chi tiêu

API nhỏ bằng FastAPI để ghi và đọc danh sách chi tiêu.

## Cài đặt

```bash
python -m venv .venv
source .venv/bin/activate
pip install fastapi uvicorn pytest httpx
```

## Chạy

```bash
uvicorn main:app --reload
```

## Kiểm thử

```bash
pytest -q
```

## Ví dụ

```bash
curl -X POST http://127.0.0.1:8000/expenses \\
  -H "Content-Type: application/json" \\
  -d '{"title":"Cà phê","amount":25000,"category":"ăn uống"}'
```

Đặt API key trong biến môi trường `ITLR_DEMO_API_KEY`, không ghi key thật vào README.
''',
}


def solution_for(slug: str) -> str | None:
    return SOLUTIONS.get(slug)
