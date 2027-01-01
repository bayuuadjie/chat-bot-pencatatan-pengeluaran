import json
import sqlite3
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()
client = genai.Client()

DB_NAME = "keuangan.db"
BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Chatbot Pencatat Pengeluaran")


class ChatRequest(BaseModel):
    message: str


def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS pengeluaran (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tanggal TEXT,
            item TEXT,
            nominal INTEGER,
            kategori TEXT
        )
        """
    )
    conn.commit()
    conn.close()


def simpan_pengeluaran(item: str, nominal: int, kategori: str):
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    tanggal = datetime.now().strftime("%Y-%m-%d %H:%M")
    c.execute(
        "INSERT INTO pengeluaran (tanggal, item, nominal, kategori) VALUES (?, ?, ?, ?)",
        (tanggal, item, int(nominal), kategori),
    )
    conn.commit()
    conn.close()


def ambil_rekap():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("SELECT id, tanggal, item, nominal, kategori FROM pengeluaran ORDER BY id DESC")
    rows = c.fetchall()
    conn.close()

    items = [
        {"id": r[0], "tanggal": r[1], "item": r[2], "nominal": r[3], "kategori": r[4]}
        for r in rows
    ]
    total = sum(r["nominal"] for r in items)

    per_kategori = {}
    for r in items:
        kat = r["kategori"] or "Lainnya"
        per_kategori[kat] = per_kategori.get(kat, 0) + r["nominal"]

    return {"total": total, "count": len(items), "per_kategori": per_kategori, "items": items}


def proses_pesan(pesan_user: str) -> dict:
    prompt = f"""
    Kamu adalah asisten pencatat keuangan pribadi yang ramah.
    Analisis pesan pengguna berikut: "{pesan_user}"

    Aturan:
    1. Jika pengguna melaporkan pengeluaran (bisa lebih dari 1 item), set 'aksi' menjadi 'CATAT', dan masukkan daftar item ke 'data'. Nominal harus berupa angka bulat (contoh: 20rb -> 20000).
    2. Jika pengguna meminta rekap, total, atau laporan, set 'aksi' menjadi 'REKAP'.
    3. Selain itu (sapaan/obrolan biasa), set 'aksi' menjadi 'OBROL', dan berikan balasan ramah di 'balasan_bot'.

    Balas HANYA dengan format JSON valid seperti contoh ini:
    {{
        "aksi": "CATAT" | "REKAP" | "OBROL",
        "data": [
            {{"item": "Nasi Goreng", "nominal": 20000, "kategori": "Makanan"}}
        ],
        "balasan_bot": "Sip, sudah dicatat ya!"
    }}
    """

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    return json.loads(response.text)


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/", response_class=HTMLResponse)
def index():
    html_path = BASE_DIR / "templates" / "index.html"
    return html_path.read_text(encoding="utf-8")


@app.get("/api/rekap")
def api_rekap():
    return ambil_rekap()


@app.delete("/api/rekap")
def api_hapus_rekap():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute("DELETE FROM pengeluaran")
    conn.commit()
    conn.close()
    return {"status": "ok"}


@app.post("/api/chat")
def api_chat(req: ChatRequest):
    pesan = req.message.strip()
    if not pesan:
        raise HTTPException(status_code=400, detail="Pesan tidak boleh kosong.")

    try:
        hasil = proses_pesan(pesan)
        aksi = hasil.get("aksi", "OBROL")
        balasan = hasil.get("balasan_bot", "Siap.")
        data_item = hasil.get("data", [])

        if aksi == "CATAT":
            for d in data_item:
                simpan_pengeluaran(
                    item=str(d.get("item", "Item")),
                    nominal=int(d.get("nominal", 0)),
                    kategori=str(d.get("kategori", "Lainnya")),
                )

        return {
            "aksi": aksi,
            "balasan_bot": balasan,
            "data": data_item,
            "rekap": ambil_rekap(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
