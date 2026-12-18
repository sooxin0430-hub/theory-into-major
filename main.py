import os
import logging
import socket
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from contextlib import closing
from urllib.parse import urlsplit
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = FastAPI(title="理论入专业 API", version="1.0.0")
logger = logging.getLogger("uvicorn.error")

class GenerateRequest(BaseModel):
    course: str = Field(default="马克思主义基本原理", max_length=120)
    major: str = Field(min_length=1, max_length=120)
    year: str = Field(default="本科三年级", max_length=60)
    scene: str = Field(default="专业学习与技术实践", max_length=120)
    theory: str = Field(min_length=1, max_length=200)
    requirements: str = Field(default="", max_length=2000)


class GameResultRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=160)
    student_name: str = Field(min_length=1, max_length=100)
    student_code: str = Field(min_length=1, max_length=100)
    course: str = Field(default="马克思主义基本原理", max_length=120)
    department: str = Field(default="", max_length=120)
    major: str = Field(default="", max_length=120)
    chapter: str = Field(default="", max_length=200)
    knowledge_point: str = Field(default="", max_length=300)
    score: float = Field(ge=0, le=100)
    total_score: float = Field(default=100, gt=0, le=100)
    answers: dict = Field(default_factory=dict)
    submitted_at: str | None = None

@app.get("/",response_class=HTMLResponse)
def home():
    html_file = BASE_DIR / "index.html"
    return HTMLResponse(content=html_file.read_text(encoding="utf-8"))

@app.get("/game")
def game():
    return FileResponse(BASE_DIR / "game.html")
    
@app.get("/health")
def health():
    return {"status": "ok", "service": "理论入专业"}


@app.get("/diagnostics/dns")
def diagnostics_dns():
    """公开的无密钥 DNS 检查；不发起数据库写入。"""
    supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    parsed_url = urlsplit(supabase_url)
    hostname = parsed_url.hostname

    if not supabase_url:
        return {"ok": False, "stage": "config", "message": "SUPABASE_URL 未读取到"}

    if not hostname:
        return {"ok": False, "stage": "config", "message": "SUPABASE_URL 中没有有效主机名"}

    try:
        addresses = sorted({
            item[4][0]
            for item in socket.getaddrinfo(hostname, parsed_url.port or 443)
        })
        return {
            "ok": True,
            "stage": "dns",
            "hostname": hostname,
            "resolved": True,
            "address_count": len(addresses),
        }
    except socket.gaierror as exc:
        logger.exception(
            "Public DNS diagnostic failed: hostname=%r error_type=%s error=%s",
            hostname,
            type(exc).__name__,
            str(exc),
        )
        return {
            "ok": False,
            "stage": "dns",
            "hostname": hostname,
            "resolved": False,
            "error_type": type(exc).__name__,
            "error": str(exc),
        }

@app.post("/api/generate")
async def generate(req: GenerateRequest):
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "https://api.siliconflow.cn/v1").strip().rstrip("/")
    model = os.getenv("LLM_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash").strip()
    if not api_key:
        raise HTTPException(status_code=503, detail="云端尚未配置模型 API Key，请在部署平台的环境变量中设置 LLM_API_KEY。")

    system_prompt = """你是一名严谨的高校《马克思主义基本原理》课程教学设计助手。请为不同专业本科生设计专业场景教学案例。\n\n要求：\n1. 理论表述准确，紧扣用户给出的理论知识点，不要把理论概念泛化或混淆。\n2. 选择与学生专业真正相关的场景，解释场景事实与理论原理的对应关系，不能只做关键词拼接。\n3. 不确定的企业数据、时间、人物、政策或技术细节不得编造；缺少可靠事实时明确标注为“假设性教学情境”。\n4. 输出适合教师课堂使用的中文内容，结构清晰、具体、可讨论。\n5. 依次输出：一、案例标题；二、专业场景描述；三、案例中的关键问题；四、理论知识点解析（概念、对应关系、逻辑链条）；五、课堂讨论题（3题）；六、教师使用建议；七、事实核验提示。\n6. 避免空话套话，建议控制在1200—1800字。"""
    user_prompt = f"""请根据以下教学信息生成案例：\n课程：{req.course}\n学生专业：{req.major}\n年级：{req.year}\n案例侧重点：{req.scene}\n理论知识点：{req.theory}\n教学要求：{req.requirements or '无额外要求'}\n\n请特别说明专业场景中的哪些具体因素对应理论中的哪些概念，并给出清晰的分析过程。"""

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.6,
        "max_tokens": 3000,
    }
    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
        if response.status_code >= 400:
            detail = "模型服务返回错误，请检查 API Key、模型名称、账户余额或模型调用权限。"
            try:
                err = response.json()
                detail = err.get("message") or err.get("error", {}).get("message") or detail
            except Exception:
                pass
            raise HTTPException(status_code=502, detail=detail[:500])
        data = response.json()
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, list):
            content = "\n".join(str(x.get("text", x)) if isinstance(x, dict) else str(x) for x in content)
        if not content:
            raise ValueError("模型返回内容为空")
        return {"content": content}
    except HTTPException:
        raise
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="模型响应超时，请稍后重试。")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"调用模型失败：{str(exc)[:300]}")

# Classroom results are isolated by a random classroom ID derived from a
# private teacher token. Only the public classroom ID is included in the QR.
ROOM_RE = re.compile(r"[0-9a-f]{32}")
SUBMISSION_RE = re.compile(r"[0-9a-f]{32}\.[0-9a-f]{32}")

def room_id_for(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:32]

@app.post("/api/game-classrooms")
def create_game_classroom():
    token = secrets.token_hex(32)
    return {"classroom_id": room_id_for(token), "teacher_token": token}

def result_db():
    path = os.getenv("GAME_RESULTS_DB", str(BASE_DIR / "game_results.sqlite3"))
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("CREATE TABLE IF NOT EXISTS game_results_cache (session_id TEXT PRIMARY KEY, classroom_id TEXT NOT NULL, payload TEXT NOT NULL, synced INTEGER NOT NULL DEFAULT 0)")
    conn.execute("CREATE INDEX IF NOT EXISTS classroom_idx ON game_results_cache(classroom_id)")
    return conn

def local_save(row, room):
    with closing(result_db()) as conn, conn:
        conn.execute("INSERT OR IGNORE INTO game_results_cache(session_id,classroom_id,payload) VALUES(?,?,?)", (row["session_id"], room, json.dumps(row, ensure_ascii=False)))
        payload, synced = conn.execute("SELECT payload,synced FROM game_results_cache WHERE session_id=?", (row["session_id"],)).fetchone()
    return json.loads(payload), bool(synced)

def local_rows(room):
    with closing(result_db()) as conn:
        return [(json.loads(payload), bool(synced)) for payload,synced in conn.execute("SELECT payload,synced FROM game_results_cache WHERE classroom_id=?", (room,))]

def mark_synced(session_id):
    with closing(result_db()) as conn, conn:
        conn.execute("UPDATE game_results_cache SET synced=1 WHERE session_id=?", (session_id,))

def supabase_config():
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        return None
    return url + "/rest/v1/game_results", {"apikey": key, "Authorization": "Bearer " + key}

@app.post("/api/game-results")
async def save_game_result(req: GameResultRequest):
    if not SUBMISSION_RE.fullmatch(req.session_id):
        raise HTTPException(400, "课堂链接已过期或缺少课堂编号，请扫描教师新生成的二维码。")
    room = req.session_id.split(".")[0]
    row = req.model_dump()
    row["submitted_at"] = datetime.now(timezone.utc).isoformat()
    if len(json.dumps(row, ensure_ascii=False).encode("utf-8")) > 300000:
        raise HTTPException(413, "答卷数据过大。")
    try:
        row, synced = local_save(row, room)
    except sqlite3.Error:
        logger.exception("Classroom result cache write failed")
        raise HTTPException(503, "服务器成绩暂存失败，请稍后重试。")
    # The same submission ID is reused when retrying, avoiding duplicate records.
    config = supabase_config()
    if config and not synced:
        url, headers = config
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                existing = await client.get(url, headers=headers, params={"session_id": "eq." + row["session_id"], "select": "session_id", "limit": 1})
                existing.raise_for_status()
                if not existing.json():
                    response = await client.post(url, headers={**headers, "Prefer": "return=minimal"}, json=row)
                    response.raise_for_status()
            mark_synced(row["session_id"])
            synced = True
        except (httpx.HTTPError, ValueError, sqlite3.Error) as exc:
            logger.warning("Remote result persistence unavailable (%s); local server copy retained", type(exc).__name__)
    return {"ok": True, "storage": "supabase" if synced else "server", "message": "成绩已提交，可在教师看板查看"}

@app.get("/api/game-results/{classroom_id}")
async def get_game_results(classroom_id: str, x_teacher_token: str = Header(default="")):
    if not ROOM_RE.fullmatch(classroom_id) or not re.fullmatch(r"[0-9a-f]{64}", x_teacher_token) or not hmac.compare_digest(room_id_for(x_teacher_token), classroom_id):
        raise HTTPException(403, "无权查看该课堂成绩。")
    try:
        cached = local_rows(classroom_id)
        rows = {r["session_id"]: r for r, synced in cached}
    except sqlite3.Error:
        logger.exception("Classroom result cache read failed")
        raise HTTPException(503, "服务器暂时无法读取成绩。")
    config = supabase_config()
    status = "server"
    if config:
        url, headers = config
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                offset = 0
                while True:
                    response = await client.get(url, headers=headers, params={"session_id": "like." + classroom_id + ".*", "select": "*", "order": "submitted_at.desc,session_id.asc", "limit": 500, "offset": offset})
                    response.raise_for_status()
                    page = response.json()
                    for row in page:
                        if str(row.get("session_id", "")).startswith(classroom_id + "."):
                            rows.setdefault(row["session_id"], row)
                    if len(page) < 500:
                        break
                    offset += len(page)
            status = "supabase" if all(synced for _, synced in cached) else "fallback"
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Remote result query unavailable (%s); showing server cache", type(exc).__name__)
            status = "fallback"
    records = sorted(rows.values(), key=lambda r: str(r.get("submitted_at") or ""), reverse=True)
    from fastapi.responses import JSONResponse
    return JSONResponse({"records": records, "storage": status}, headers={"Cache-Control": "no-store"})
