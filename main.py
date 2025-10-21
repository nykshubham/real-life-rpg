import os
import sqlite3
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional
from sqlalchemy import create_engine, Column, Integer, String, Float
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
import httpx
import requests
from typing import List


# =========================
# SQLAlchemy (Users only)
# =========================
SQLALCHEMY_DATABASE_URL = "sqlite:///./rpg.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class UserDB(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String)
    age = Column(Integer, nullable=True)
    weight = Column(Float, nullable=True)
    height = Column(Float, nullable=True)
    bmi = Column(Float, nullable=True)
    bmi_category = Column(String, nullable=True)
    city = Column(String, nullable=True)
    work_status = Column(String, nullable=True)
    work_type = Column(String, nullable=True)
    about = Column(String, nullable=True)
    photo_path = Column(String, nullable=True)

Base.metadata.create_all(bind=engine)

# =========================
# App + Config
# =========================
DATABASE_NAME = "rpg.db"
PHOTO_DIR = "user_photos"

rpg = FastAPI(title="Real-Life RPG Backend", version="1.1")

# Static user photos
os.makedirs(PHOTO_DIR, exist_ok=True)
rpg.mount("/user_photos", StaticFiles(directory=PHOTO_DIR), name="user_photos")

# CORS
rpg.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# =========================
# DB bootstrap
# =========================
def init_db():
    conn = sqlite3.connect(DATABASE_NAME)

    # Users
    conn.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT,
        age INTEGER,
        weight REAL, 
        height REAL,
        bmi REAL,
        bmi_category TEXT, 
        city TEXT,
        work_status TEXT,
        work_type TEXT,
        about TEXT,
        photo_path TEXT
    )
    """)

    # Health
    conn.execute("""
    CREATE TABLE IF NOT EXISTS health_details (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, 
        health_issues TEXT,    
        health_issue_description TEXT,    
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    # Habits (unified)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS habits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, 
        habit TEXT,
        skill_built TEXT,
        why_change TEXT,
        how_change TEXT,
        habit_type TEXT,
        times_completed INTEGER DEFAULT 0,
        improve_percent REAL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    # Inventories
    conn.execute("""
    CREATE TABLE IF NOT EXISTS inventories (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL, 
        item TEXT,
        type TEXT,
        value REAL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    # Weight Logs
    conn.execute("""
    CREATE TABLE IF NOT EXISTS weight_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        weight REAL NOT NULL,
        diff REAL DEFAULT 0,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    )
    """)

    # Projects (simple todo-style list)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL
    )
    """)



    # 🔥 Drop legacy skills table if it exists
    conn.execute("DROP TABLE IF EXISTS skills")

    conn.commit()
    conn.close()

init_db()

# =========================
# Dependencies
# =========================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# =========================
# Utilities
# =========================
def check_user_exists(conn, user_id: int):
    return conn.execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone() is not None

def get_record_by_id(conn, table_name: str, record_id: int):
    return conn.execute(f"SELECT id FROM {table_name} WHERE id = ?", (record_id,)).fetchone() is not None

def execute_dynamic_update(conn, table_name: str, record_id: int, updated_fields: dict):
    if not updated_fields:
        return
    set_sql = ", ".join([f"{k} = ?" for k in updated_fields.keys()])
    values = list(updated_fields.values()) + [record_id]
    conn.execute(f"UPDATE {table_name} SET {set_sql} WHERE id = ?", tuple(values))
    conn.commit()

def get_bmi_from_api(weight: float, height: float):
    url = f"https://bmicalculatorapi.vercel.app/api/bmi/{weight}/{height}"
    try:
        r = httpx.get(url, timeout=5.0)
        r.raise_for_status()
        data = r.json()
        bmi_value = data.get("bmi")
        category = data.get("Category") or data.get("category")
        return {
            "bmi": round(bmi_value, 2) if bmi_value else None,
            "bmi_category": category
        }
    except Exception as e:
        print("BMI API error:", e)
        return {"bmi": None, "bmi_category": None}

def backfill_bmi_for_existing_users():
    conn = sqlite3.connect(DATABASE_NAME)
    rows = conn.execute("SELECT id, weight, height FROM users").fetchall()
    for user_id, weight, height in rows:
        if weight and height:
            bmi_data = get_bmi_from_api(weight, height)
            conn.execute(
                "UPDATE users SET bmi = ?, bmi_category = ? WHERE id = ?",
                (bmi_data["bmi"], bmi_data["bmi_category"], user_id),
            )
    conn.commit()
    conn.close()
    print("✅ BMI and category updated for all existing users.")

# Call once on start
backfill_bmi_for_existing_users()

# =========================
# Pydantic Models
# =========================
class UserBase(BaseModel):
    name: str
    age: Optional[int] = None
    weight: Optional[float] = None
    height: Optional[float] = None
    bmi: Optional[float] = None
    bmi_category: Optional[str] = None
    city: Optional[str] = None
    work_status: Optional[str] = None
    work_type: Optional[str] = None
    about: Optional[str] = None
    photo_path: Optional[str] = None

class UserUpdate(UserBase):
    pass

class HealthIn(BaseModel):
    user_id: int
    health_issues: str
    health_issue_description: str

class HealthUpdate(BaseModel):
    user_id: Optional[int] = None
    health_issues: Optional[str] = None
    health_issue_description: Optional[str] = None


class InventoryIn(BaseModel):
    user_id: int
    item: str
    type: str
    value: float = 0

class InventoryUpdate(BaseModel):
    user_id: Optional[int] = None
    item: Optional[str] = None
    type: Optional[str] = None
    value: Optional[float] = None

class WeightLogIn(BaseModel):
    user_id: int
    date: str
    weight: float

class WeightLogUpdate(BaseModel):
    user_id: Optional[int] = None
    date: Optional[str] = None
    weight: Optional[float] = None
    diff: Optional[float] = None

class ProjectIn(BaseModel):
    name: str



# =========================
# Users
# =========================
@rpg.get("/users")
def list_users(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    users = db.query(UserDB).offset(skip).limit(limit).all()
    user_list = []
    for u in users:
        user_list.append({
            "id": u.id,
            "name": u.name,
            "age": u.age,
            "weight": u.weight,
            "height": u.height,
            "bmi": u.bmi,
            "bmi_category": u.bmi_category,
            "city": u.city,
            "work_status": u.work_status,
            "work_type": u.work_type,
            "about": u.about,
            "photo_path": u.photo_path
        })
    return {"status": "ok", "users": user_list}

@rpg.post("/users")
def create_user(user: UserBase):
    conn = sqlite3.connect(DATABASE_NAME)
    data = user.model_dump()

    # Auto BMI
    if data.get("weight") is not None and data.get("height") is not None:
        try:
            bmi_data = get_bmi_from_api(data["weight"], data["height"])
            if bmi_data and bmi_data.get("bmi") is not None:
                data["bmi"] = bmi_data["bmi"]
                data["bmi_category"] = bmi_data.get("bmi_category")
        except Exception as e:
            print(f"Error fetching BMI data: {e}")
            if data["height"] and data["height"] > 0:
                bmi = data["weight"] / (data["height"] ** 2)
                data["bmi"] = round(bmi, 2)
                if bmi < 18.5:
                    data["bmi_category"] = "Underweight"
                elif bmi < 25:
                    data["bmi_category"] = "Normal weight"
                elif bmi < 30:
                    data["bmi_category"] = "Overweight"
                else:
                    data["bmi_category"] = "Obese"

    # Insert user
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO users 
        (name, age, weight, height, bmi, bmi_category, city, work_status, work_type, about, photo_path) 
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            data.get("name"),
            data.get("age"),
            data.get("weight"),
            data.get("height"),
            data.get("bmi"),
            data.get("bmi_category"),
            data.get("city"),
            data.get("work_status"),
            data.get("work_type"),
            data.get("about"),
            data.get("photo_path")
        )
    )
    conn.commit()
    user_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # ✅ Auto-assign avatar if `user_photos/{user_id}.jpg` exists
    possible_path = os.path.join(PHOTO_DIR, f"{user_id}.jpg")
    if os.path.exists(possible_path):
        relative_path = f"/user_photos/{user_id}.jpg"
        conn.execute("UPDATE users SET photo_path = ? WHERE id = ?", (relative_path, user_id))
        conn.commit()
        data["photo_path"] = relative_path

    conn.close()
    return {"id": user_id, **data}


@rpg.patch("/users/{user_id}")
def update_user(user_id: int, update_data: UserUpdate):
    conn = sqlite3.connect(DATABASE_NAME)
    if not get_record_by_id(conn, "users", user_id):
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    current = conn.execute(
        "SELECT weight, height, bmi, bmi_category FROM users WHERE id = ?", 
        (user_id,)
    ).fetchone()

    updated_fields = update_data.model_dump(exclude_none=True)

    if "weight" in updated_fields or "height" in updated_fields:
        weight = updated_fields.get("weight", current[0])
        height = updated_fields.get("height", current[1])
        if weight is not None and height is not None and height > 0:
            try:
                bmi_data = get_bmi_from_api(weight, height)
                if bmi_data and bmi_data.get("bmi") is not None:
                    updated_fields["bmi"] = bmi_data["bmi"]
                    updated_fields["bmi_category"] = bmi_data.get("bmi_category")
                else:
                    bmi = weight / (height ** 2)
                    updated_fields["bmi"] = round(bmi, 2)
                    if bmi < 18.5:
                        updated_fields["bmi_category"] = "Underweight"
                    elif bmi < 25:
                        updated_fields["bmi_category"] = "Normal weight"
                    elif bmi < 30:
                        updated_fields["bmi_category"] = "Overweight"
                    else:
                        updated_fields["bmi_category"] = "Obese"
            except Exception as e:
                print(f"Error updating BMI data: {e}")
                if current[2] is not None:
                    updated_fields["bmi"] = current[2]
                    updated_fields["bmi_category"] = current[3]

    if updated_fields:
        execute_dynamic_update(conn, "users", user_id, updated_fields)
    conn.close()
    return {"status": "ok", "message": "User updated"}

# =========================
# Health
# =========================
@rpg.get("/health_details")
def get_health():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, user_id, health_issues, health_issue_description FROM health_details").fetchall()
    conn.close()
    return [dict(row) for row in rows]

@rpg.post("/health_details")
def add_health_detail(health_data: HealthIn):
    conn = sqlite3.connect(DATABASE_NAME)
    if not check_user_exists(conn, health_data.user_id):
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")
    conn.execute(
        "INSERT INTO health_details (user_id, health_issues, health_issue_description) VALUES (?, ?, ?)",
        (health_data.user_id, health_data.health_issues, health_data.health_issue_description)
    )
    conn.commit()
    conn.close()
    return {"status": "ok", "message": "Health detail added"}

@rpg.patch("/health_details/{record_id}")
def update_health_detail(record_id: int, update_data: HealthUpdate):
    conn = sqlite3.connect(DATABASE_NAME)
    if not get_record_by_id(conn, "health_details", record_id):
        conn.close()
        raise HTTPException(status_code=404, detail="Health record not found")
    execute_dynamic_update(conn, "health_details", record_id, update_data.model_dump(exclude_none=True))
    conn.close()
    return {"status": "ok", "message": "Health detail updated"}
    

# =========================
# Inventories
# =========================
@rpg.get("/inventories")
def list_inventories():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, user_id, item, type, value FROM inventories").fetchall()
    conn.close()
    return [dict(row) for row in rows]

@rpg.post("/inventories")
def add_inventory(inventory_data: InventoryIn):
    conn = sqlite3.connect(DATABASE_NAME)
    if not check_user_exists(conn, inventory_data.user_id):
        conn.close()
        raise HTTPException(status_code=404, detail=f"User ID {inventory_data.user_id} not found. Cannot create inventory item.")
    try:
        conn.execute(
            "INSERT INTO inventories (user_id, item, type, value) VALUES (?, ?, ?, ?)", 
            (inventory_data.user_id, inventory_data.item, inventory_data.type, inventory_data.value)
        )
        conn.commit()
    except Exception as e:
        conn.close()
        raise HTTPException(status_code=500, detail=f"Database error during inventory insertion: {e}")
    conn.close()
    return {"status": "ok", "message": "Inventory item added successfully", "data": inventory_data.model_dump()}

@rpg.patch("/inventories/{inventory_id}")
def update_inventory(inventory_id: int, update_data: InventoryUpdate):
    conn = sqlite3.connect(DATABASE_NAME)
    updated_fields = update_data.model_dump(exclude_none=True)
    if not updated_fields:
        conn.close()
        return {"status": "ok", "message": "No fields provided for update."}
    if not get_record_by_id(conn, "inventories", inventory_id):
        conn.close()
        raise HTTPException(status_code=404, detail=f"Inventory record ID {inventory_id} not found.")
    if 'user_id' in updated_fields and not check_user_exists(conn, updated_fields['user_id']):
        conn.close()
        raise HTTPException(status_code=404, detail=f"New User ID {updated_fields['user_id']} not found. Cannot update Foreign Key.")
    execute_dynamic_update(conn, "inventories", inventory_id, updated_fields)
    conn.close()
    return {"status": "ok", "message": f"Inventory record {inventory_id} updated successfully.", "updated_fields": updated_fields}

@rpg.get("/stoic_quote")
def get_quote():
    try:
        r = requests.get("https://stoic-quotes.com/api/quote", timeout=5)
        r.raise_for_status()
        data = r.json()

        # This API returns a list, so grab the first quote
        quote_data = data[0] if isinstance(data, list) else data
        return {
            "quote": quote_data.get("body", "Endure and persist — this is the key to strength."),
            "author": quote_data.get("author", "Unknown Stoic")
        }
    except Exception as e:
        print("Error fetching quote:", e)
        return {
            "quote": "Waste no more time arguing what a good man should be. Be one.",
            "author": "Marcus Aurelius"
        }
@rpg.get("/weight_logs")
def list_weight_logs(user_id: Optional[int] = None):
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    if user_id:
        rows = conn.execute("SELECT * FROM weight_logs WHERE user_id = ? ORDER BY date ASC", (user_id,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM weight_logs ORDER BY date ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@rpg.post("/weight_logs")
def add_weight_log(log: WeightLogIn):
    conn = sqlite3.connect(DATABASE_NAME)

    if not check_user_exists(conn, log.user_id):
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    # Get last recorded weight for diff
    last = conn.execute(
        "SELECT weight FROM weight_logs WHERE user_id = ? ORDER BY date DESC LIMIT 1",
        (log.user_id,)
    ).fetchone()
    diff = log.weight - last[0] if last else 0

    conn.execute(
        "INSERT INTO weight_logs (user_id, date, weight, diff) VALUES (?, ?, ?, ?)",
        (log.user_id, log.date, log.weight, diff)
    )
    conn.commit()
    log_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return {"status": "ok", "id": log_id, "diff": diff}


@rpg.patch("/weight_logs/{log_id}")
def update_weight_log(log_id: int, update_data: WeightLogUpdate):
    conn = sqlite3.connect(DATABASE_NAME)
    if not get_record_by_id(conn, "weight_logs", log_id):
        conn.close()
        raise HTTPException(status_code=404, detail="Weight log not found")
    execute_dynamic_update(conn, "weight_logs", log_id, update_data.model_dump(exclude_none=True))
    conn.close()
    return {"status": "ok", "message": f"Weight log {log_id} updated"}


@rpg.delete("/weight_logs/{log_id}")
def delete_weight_log(log_id: int):
    conn = sqlite3.connect(DATABASE_NAME)
    conn.execute("DELETE FROM weight_logs WHERE id = ?", (log_id,))
    conn.commit()
    conn.close()
    return {"status": "ok", "message": f"Weight log {log_id} deleted"}

@rpg.get("/projects")
def list_projects():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, name FROM projects ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]

@rpg.post("/projects")
def add_project(project: ProjectIn):
    conn = sqlite3.connect(DATABASE_NAME)
    conn.execute("INSERT INTO projects (name) VALUES (?)", (project.name,))
    conn.commit()
    project_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.close()
    return {"status": "ok", "id": project_id, "name": project.name}

@rpg.delete("/projects/{project_id}")
def delete_project(project_id: int):
    conn = sqlite3.connect(DATABASE_NAME)
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    conn.commit()
    conn.close()
    return {"status": "ok", "message": f"Project {project_id} deleted"}


#static images
rpg.mount("/static", StaticFiles(directory="static"), name="static")

@rpg.get("/pictures/random")
def get_random_picture():
    import os, random
    folder = "static/pictures"
    files = [f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".png", ".jpeg", ".webp"))]
    if not files:
        return {"url": None}
    chosen = random.choice(files)
    return {"url": f"/static/pictures/{chosen}"}


# =========================
# Whole DB dump (no skills)
# =========================
@rpg.get("/api/data")
def get_all_data():
    conn = sqlite3.connect(DATABASE_NAME)
    conn.row_factory = sqlite3.Row
    users = conn.execute("SELECT * FROM users").fetchall()
    health = conn.execute("SELECT * FROM health_details").fetchall()
    habits = conn.execute("SELECT * FROM habits").fetchall()
    inventories = conn.execute("SELECT * FROM inventories").fetchall()
    conn.close()
    return {
        "users": [dict(r) for r in users],
        "health": [dict(r) for r in health],
        "habits": [dict(r) for r in habits],
        "inventory": [dict(r) for r in inventories]
    }
