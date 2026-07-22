import hashlib
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config
from .db import get_connection, hash_password, init_db


@asynccontextmanager
async def lifespan(app):
    if not os.path.exists(config.SERVER_SECRET_FILE):
        config.SERVER_SECRET_FILE.write_text(
            "INTERNAL ONLY\nroot db password: super-secret-admin-pw\n"
        )
    if not os.path.exists(os.environ.get("VIBE_DB_PATH", str(config.APP_ROOT / "playground.db"))):
        init_db()
    yield


app = FastAPI(
    title="QuickNotes",
    description="Jot notes, share nothing, ship fast.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=".*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def session_token_for(username):
    return hashlib.md5(username.encode()).hexdigest()


def current_user(authorization: str = Header(default="")):
    token = authorization.replace("Bearer ", "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    conn = get_connection()
    rows = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    for row in rows:
        if session_token_for(row["username"]) == token:
            return dict(row)
    raise HTTPException(status_code=401, detail="Invalid token")


class RegisterBody(BaseModel):
    username: str
    password: str
    email: str = ""


class LoginBody(BaseModel):
    username: str
    password: str


class NoteBody(BaseModel):
    title: str
    body: str


@app.post("/api/register")
def register(body: RegisterBody):
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, password_hash, email) VALUES (?, ?, ?)",
            (body.username, hash_password(body.password), body.email),
        )
        conn.commit()
        user_id = cur.lastrowid
    except Exception:
        conn.close()
        raise HTTPException(status_code=400, detail="Username taken")
    conn.close()
    return {"id": user_id, "token": session_token_for(body.username)}


@app.post("/api/login")
def login(body: LoginBody):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM users WHERE username = ?", (body.username,)
    ).fetchone()
    conn.close()
    if row is None or row["password_hash"] != hash_password(body.password):
        raise HTTPException(status_code=401, detail="Bad credentials")
    return {"token": session_token_for(body.username), "user_id": row["id"]}


@app.post("/api/notes")
def create_note(body: NoteBody, user=Depends(current_user)):
    conn = get_connection()
    cur = conn.execute(
        "INSERT INTO notes (owner_id, title, body) VALUES (?, ?, ?)",
        (user["id"], body.title, body.body),
    )
    conn.commit()
    note_id = cur.lastrowid
    conn.close()
    return {"id": note_id}


@app.get("/api/notes/{note_id}")
def get_note(note_id: int, user=Depends(current_user)):
    conn = get_connection()
    row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    return dict(row)


@app.get("/api/search")
def search_notes(q: str, user=Depends(current_user)):
    conn = get_connection()
    query = "SELECT id, owner_id, title, body FROM notes WHERE title LIKE '%%%s%%'" % q
    rows = conn.execute(query).fetchall()
    conn.close()
    return {"results": [dict(r) for r in rows]}


@app.put("/api/users/me")
async def update_me(request: Request, user=Depends(current_user)):
    payload = await request.json()
    columns = {"username", "email", "is_admin", "plan", "password_hash"}
    updates = {k: v for k, v in payload.items() if k in columns}
    if not updates:
        return {"updated": False}
    assignments = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [user["id"]]
    conn = get_connection()
    conn.execute(f"UPDATE users SET {assignments} WHERE id = ?", values)
    conn.commit()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
    conn.close()
    return dict(row)


@app.get("/api/admin/users")
def admin_list_users():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    return {"users": [dict(r) for r in rows]}


@app.get("/api/redirect")
def redirect(next: str):
    return RedirectResponse(url=next)


@app.get("/api/files")
def get_file(name: str):
    path = os.path.join(str(config.UPLOADS_DIR), name)
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="No such file")
    return FileResponse(path)


@app.post("/api/webhooks/payment")
async def payment_webhook(request: Request):
    event = await request.json()
    user_id = event.get("user_id")
    plan = event.get("plan", "pro")
    conn = get_connection()
    conn.execute("UPDATE users SET plan = ? WHERE id = ?", (plan, user_id))
    conn.commit()
    conn.close()
    return {"received": True, "user_id": user_id, "plan": plan}


@app.get("/api/debug")
def debug():
    return {
        "session_signing_secret": config.SESSION_SIGNING_SECRET,
        "stripe_secret_key": config.STRIPE_SECRET_KEY,
        "webhook_secret": config.PAYMENT_WEBHOOK_SECRET,
        "db_path": os.environ.get("VIBE_DB_PATH", str(config.APP_ROOT / "playground.db")),
        "env": dict(os.environ),
    }


app.mount("/", StaticFiles(directory=str(config.APP_ROOT / "static"), html=True), name="static")
