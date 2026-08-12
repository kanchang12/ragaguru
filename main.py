"""RagaGuru — free Indian classical raga practice. No login, no payment."""
import os, json
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy import Integer, String, DateTime
from pydantic import BaseModel
from datetime import datetime, timezone
from pitch_engine import transcribe_audio, check_note_accuracy

# ── DB (SQLite) ──────────────────────────────────────────────────
engine = create_async_engine("sqlite+aiosqlite:///./ragaguru.db", echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase):
    pass

class PracticeSession(Base):
    __tablename__ = "practice_sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    raga_id: Mapped[str] = mapped_column(String(64))
    lesson_number: Mapped[int] = mapped_column(Integer, default=0)
    notes_attempted: Mapped[int] = mapped_column(Integer, default=0)
    notes_correct: Mapped[int] = mapped_column(Integer, default=0)
    practiced_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))

# ── APP ──────────────────────────────────────────────────────────
app = FastAPI(title="RagaGuru", version="3.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.exception_handler(Exception)
async def _debug_500(request, exc):
    import traceback
    traceback.print_exc()
    return JSONResponse(status_code=500, content={"error": type(exc).__name__, "detail": str(exc)[:300]})

app.mount("/static", StaticFiles(directory="static"), name="static")

RAGA_DIR = os.path.join(os.path.dirname(__file__), "ragas")

@app.on_event("startup")
async def startup():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

# ── PAGES ────────────────────────────────────────────────────────
@app.get("/")
def root():
    return FileResponse("static/index.html")

@app.get("/raga")
def raga_page():
    return FileResponse("static/raga.html")

@app.get("/manifest.json")
def manifest():
    return FileResponse("static/manifest.json", media_type="application/manifest+json")

@app.get("/sw.js")
def service_worker():
    return FileResponse("static/sw.js", media_type="application/javascript")

@app.get("/terms")
def terms_page():
    return FileResponse("static/terms.html")

@app.get("/thanks")
def thanks_page():
    return FileResponse("static/thanks.html")

@app.get("/privacy")
def privacy_page():
    return FileResponse("static/privacy.html")

# ── RAGA API ─────────────────────────────────────────────────────
@app.get("/api/status")
def status():
    return {"status": "ok", "app": "RagaGuru", "build": "3.0-open"}

@app.get("/api/ragas")
def list_ragas():
    if not os.path.isdir(RAGA_DIR):
        return {"ragas": []}
    return {"ragas": sorted(f[:-5] for f in os.listdir(RAGA_DIR) if f.endswith(".json"))}

@app.get("/api/raga/{rid}")
def get_raga(rid: str):
    path = os.path.join(RAGA_DIR, f"{rid}.json")
    if not os.path.exists(path):
        raise HTTPException(404, f"Raga '{rid}' not found")
    with open(path, encoding="utf-8") as f:
        return json.load(f)

# ── TRANSCRIBE ───────────────────────────────────────────────────
@app.post("/transcribe")
async def transcribe(file: UploadFile = File(...)):
    audio_bytes = await file.read()
    if len(audio_bytes) > 10 * 1024 * 1024:
        raise HTTPException(400, "Max 10MB.")
    try:
        return {"notes": transcribe_audio(audio_bytes)}
    except Exception as e:
        raise HTTPException(500, f"Transcription failed: {e}")

# ── CHECK NOTE ───────────────────────────────────────────────────
class CheckNoteRequest(BaseModel):
    frequency: float
    target_note: str
    target_octave: int
    tolerance_cents: float = 50.0

@app.post("/check-note")
def check_note(body: CheckNoteRequest):
    return check_note_accuracy(body.frequency, body.target_note, body.target_octave, body.tolerance_cents)

# ── PRACTICE LOG ─────────────────────────────────────────────────
class LogPracticeRequest(BaseModel):
    raga_id: str
    lesson_number: int = 0
    notes_attempted: int
    notes_correct: int

@app.post("/practice")
async def log_practice(body: LogPracticeRequest):
    async with SessionLocal() as db:
        db.add(PracticeSession(
            raga_id=body.raga_id, lesson_number=body.lesson_number,
            notes_attempted=body.notes_attempted, notes_correct=body.notes_correct))
        await db.commit()
    return {"score": round(body.notes_correct / max(body.notes_attempted, 1) * 100)}
