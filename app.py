"""课堂快问 — a one-question, real-time classroom poll.

The fixed admin entry is ``/admin``: on the first visit it asks for the
``ADMIN_KEY`` configured in the hosting platform's environment variables and
then keeps a signed session cookie.  The public fill page is ``/f/<survey id>``.
See README.md and RAILWAY_DEPLOY.md for deployment details.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import secrets
import sqlite3
import sys
import threading
from datetime import timedelta
from functools import wraps
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    abort,
    current_app,
    g,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
import segno

from constants import (
    APP_NAME,
    APP_TAGLINE,
    KIND_LABELS,
    KINDS,
    MAX_OPTIONS,
    MAX_TEXT_BOXES,
    MIN_OPTIONS,
    MIN_TEXT_BOXES,
    OPTION_MAX_LENGTH,
    PUBLIC_BASE_MAX_LENGTH,
    QUESTION_MAX_LENGTH,
    TEXT_ANSWER_MAX_LENGTH,
    WORD_CLOUD_LIMIT,
)
from database import (
    connect_db,
    decode_answers,
    init_db,
    new_survey_id,
    option_ids,
    parse_options,
    survey_from_row,
    utc_now,
)
from text_analysis import WordAnalyzer

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

LIST_SQL = """
SELECT s.id, s.question, s.kind, s.options_json, s.box_count, s.status,
       s.created_at, s.closed_at,
       COUNT(sub.id) AS submission_count,
       MAX(sub.submitted_at) AS last_submitted_at,
       MAX(sub.id) AS last_submission_id
FROM surveys s
LEFT JOIN submissions sub ON sub.survey_id = s.id
GROUP BY s.id
ORDER BY s.created_at DESC, s.rowid DESC
"""

DETAIL_SQL = """
SELECT s.id, s.question, s.kind, s.options_json, s.box_count, s.status,
       s.created_at, s.closed_at,
       COUNT(sub.id) AS submission_count,
       MAX(sub.submitted_at) AS last_submitted_at,
       MAX(sub.id) AS last_submission_id
FROM surveys s
LEFT JOIN submissions sub ON sub.survey_id = s.id
WHERE s.id = ?
GROUP BY s.id
"""


PLACEHOLDER_ADMIN_KEYS = {
    "请替换成你自己的长随机口令",
    "replace-with-a-long-random-key",
}
PLACEHOLDER_SECRET_KEYS = {
    "请替换成另一个长随机串",
    "replace-with-another-long-random-key",
}


def _is_placeholder_secret(value: str, placeholders: set[str]) -> bool:
    stripped = value.strip()
    return stripped in placeholders or stripped.startswith("请替换")


class StartupError(RuntimeError):
    """A configuration problem the teacher can fix before starting."""


class ApiError(Exception):
    def __init__(
        self,
        message: str,
        status: int = 400,
        *,
        fields: dict[str, str] | None = None,
        code: str | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.status = status
        self.fields = fields
        self.code = code


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def normalize_public_base_url(value: Any) -> str | None:
    """Validate and normalise the final public origin, or return None."""

    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) > PUBLIC_BASE_MAX_LENGTH:
        raise StartupError("PUBLIC_BASE_URL 太长了，请填写公网地址的协议、域名和端口。")
    try:
        parts = urlsplit(raw)
        _ = parts.port
    except ValueError as exc:
        raise StartupError("PUBLIC_BASE_URL 不是有效的地址。") from exc
    if parts.scheme.lower() not in {"http", "https"} or not parts.hostname:
        raise StartupError(
            "PUBLIC_BASE_URL 必须以 https:// 或 http:// 开头，并包含域名。"
        )
    if parts.username or parts.password:
        raise StartupError("PUBLIC_BASE_URL 中不要包含用户名或密码。")
    if parts.query or parts.fragment:
        raise StartupError("PUBLIC_BASE_URL 中不要包含 ? 或 # 后面的内容。")
    if parts.path not in {"", "/"}:
        raise StartupError(
            "PUBLIC_BASE_URL 只填写网站根地址，例如 https://your-app.up.railway.app，不要带 /admin 或 /f。"
        )
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _public_base_from_environment() -> str:
    """Read the public origin from ordinary env vars or common host vars.

    An explicit ``PUBLIC_BASE_URL`` always wins.  When it is omitted, the
    domain that Railway or Render injects automatically is used, which saves a
    manual variable on those platforms.
    """

    raw = (os.getenv("PUBLIC_BASE_URL") or "").strip()
    if raw:
        return raw
    railway_domain = (os.getenv("RAILWAY_PUBLIC_DOMAIN") or "").strip()
    if railway_domain:
        return (
            railway_domain
            if "://" in railway_domain
            else f"https://{railway_domain}"
        )
    return (os.getenv("RENDER_EXTERNAL_URL") or "").strip()


def _json_error(message: str, status: int, **extra: Any):
    body: dict[str, Any] = {"ok": False, "error": message}
    body.update({key: value for key, value in extra.items() if value is not None})
    return jsonify(body), status


def _clean_single_line(value: Any) -> str:
    return " ".join(str(value).split())


def _admin_session_value(admin_key: str) -> str:
    return hmac.new(
        admin_key.encode("utf-8"), b"classroom-poll-admin-session-v1", hashlib.sha256
    ).hexdigest()


def _keys_match(provided: str, expected: str) -> bool:
    # Encode first: compare_digest(str, str) rejects non-ASCII input.
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def _is_admin() -> bool:
    expected = _admin_session_value(current_app.config["ADMIN_KEY"])
    supplied = session.get("admin")
    return isinstance(supplied, str) and hmac.compare_digest(supplied, expected)


def admin_required(view):
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any):
        if not _is_admin():
            if request.path.startswith("/api/"):
                return _json_error("登录已失效，请重新打开 /admin 并输入发布口令。", 401)
            abort(404)
        return view(*args, **kwargs)

    return wrapped


def _admin_write_guard():
    """Return a response when an admin write request should be rejected."""

    if not _is_admin():
        return _json_error("登录已失效，请重新打开 /admin 并输入发布口令。", 401)
    if request.headers.get("X-Requested-With") != "classroom-admin":
        return _json_error("请求来源校验失败，请刷新页面后再试。", 403)
    return None


def _json_body() -> dict[str, Any]:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ApiError("请求内容格式不正确，请刷新页面后再试。")
    return payload


def _get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect_db(current_app.config["DB_PATH"])
    return g.db


def _fetch_survey_row(survey_id: str) -> sqlite3.Row | None:
    return _get_db().execute(DETAIL_SQL, (survey_id,)).fetchone()


def _require_survey_row(survey_id: str) -> sqlite3.Row:
    row = _fetch_survey_row(survey_id)
    if row is None:
        raise ApiError("没有找到这份问卷，可能已被删除。", 404)
    return row


def _share_payload(survey_id: str) -> dict[str, Any]:
    base = current_app.config["PUBLIC_BASE_URL"]
    return {
        "base_url": base,
        "url": f"{base}/f/{survey_id}" if base else None,
    }


def _clean_text_answer(value: Any) -> str:
    if not isinstance(value, str):
        raise ApiError("开放文本的提交内容格式不正确。")
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    # Drop control characters other than newline and tab.
    text = "".join(
        ch for ch in text if ch in "\n\t" or ord(ch) >= 32
    )
    if len(text) > TEXT_ANSWER_MAX_LENGTH:
        raise ApiError(f"每个回答框最多 {TEXT_ANSWER_MAX_LENGTH} 字，请精简后再提交。")
    return text


def _validate_submission(row: sqlite3.Row, payload: dict[str, Any]) -> dict[str, Any]:
    kind = row["kind"]
    options = parse_options(row["options_json"])
    if kind == "text":
        boxes = payload.get("boxes")
        if not isinstance(boxes, list):
            raise ApiError("提交内容格式不正确。")
        if len(boxes) != int(row["box_count"]):
            raise ApiError("回答框数量与问卷不一致，请刷新页面后再试。")
        cleaned = [_clean_text_answer(item) for item in boxes]
        if not any(cleaned):
            raise ApiError("请至少在一个回答框里写下内容。")
        return {"boxes": cleaned}

    if kind == "single":
        selected = payload.get("option_id")
        if not isinstance(selected, str) or selected not in option_ids(options):
            raise ApiError("请选择一个有效选项。")
        return {"option_id": selected}

    if kind == "multiple":
        selected_values = payload.get("option_ids")
        if not isinstance(selected_values, list):
            raise ApiError("请至少选择一个选项。")
        valid = option_ids(options)
        chosen: set[str] = set()
        for value in selected_values:
            if not isinstance(value, str) or value not in valid:
                raise ApiError("提交中包含无效选项，请刷新页面后再试。")
            chosen.add(value)
        if not chosen:
            raise ApiError("请至少选择一个选项。")
        ordered = [item["id"] for item in options if item["id"] in chosen]
        return {"option_ids": ordered}

    raise ApiError("不支持的问卷类型。", 400)


def _words_analysis(survey_id: str, revision: str, texts: list[str]) -> dict[str, Any]:
    cache = current_app.extensions["analysis_cache"]
    lock: threading.Lock = current_app.extensions["analysis_lock"]
    with lock:
        cached = cache.get(survey_id)
    if cached and cached.get("revision") == revision:
        return cached

    analyzer: WordAnalyzer = current_app.extensions["word_analyzer"]
    words = analyzer.analyze(texts, limit=WORD_CLOUD_LIMIT)
    result = {
        "revision": revision,
        "words": words,
        "word_token_total": sum(int(item["value"]) for item in words),
    }
    with lock:
        cache[survey_id] = result
    return result


def _build_detail(row: sqlite3.Row) -> dict[str, Any]:
    db = _get_db()
    survey_id = row["id"]
    submissions = db.execute(
        "SELECT id, answers_json, submitted_at FROM submissions "
        "WHERE survey_id = ? ORDER BY id DESC",
        (survey_id,),
    ).fetchall()
    total = len(submissions)
    last_id = int(submissions[0]["id"]) if submissions else 0
    revision = f"{total}:{last_id}"

    stats: dict[str, Any] = {"total": total}
    if row["kind"] in {"single", "multiple"}:
        options = parse_options(row["options_json"])
        counts = {item["id"]: 0 for item in options}
        selection_total = 0
        for submission in submissions:
            answers = decode_answers(submission["answers_json"])
            if row["kind"] == "single":
                chosen = answers.get("option_id")
                if isinstance(chosen, str) and chosen in counts:
                    counts[chosen] += 1
                    selection_total += 1
            else:
                chosen_list = answers.get("option_ids", [])
                if isinstance(chosen_list, list):
                    for chosen in chosen_list:
                        if isinstance(chosen, str) and chosen in counts:
                            counts[chosen] += 1
                            selection_total += 1
        stats["options"] = [
            {
                "id": item["id"],
                "text": item["text"],
                "count": counts[item["id"]],
                "percent": round(counts[item["id"]] / total * 100, 1) if total else 0.0,
            }
            for item in options
        ]
        stats["selection_total"] = selection_total
    else:
        box_count = int(row["box_count"])
        box_answers: list[list[dict[str, str]]] = [[] for _ in range(box_count)]
        for submission in submissions:
            answers = decode_answers(submission["answers_json"])
            boxes = answers.get("boxes", [])
            if not isinstance(boxes, list):
                continue
            for index, value in enumerate(boxes[:box_count]):
                if isinstance(value, str) and value:
                    box_answers[index].append(
                        {"text": value, "submitted_at": submission["submitted_at"]}
                    )
        stats["boxes"] = [
            {
                "index": index + 1,
                "answers": answers,
                "count": len(answers),
                "empty": total - len(answers),
            }
            for index, answers in enumerate(box_answers)
        ]
        all_texts = [answer["text"] for answers in box_answers for answer in answers]
        analysis = _words_analysis(survey_id, revision, all_texts)
        stats["words"] = analysis["words"]
        stats["word_token_total"] = analysis["word_token_total"]
        stats["answers_analysed"] = len(all_texts)

    survey = survey_from_row(row)
    return {
        "ok": True,
        "survey": survey,
        "stats": stats,
        "revision": revision,
        "share": _share_payload(survey_id),
    }


def _summary_from_new_survey(
    survey_id: str, question: str, kind: str, options: list[dict[str, str]],
    box_count: int, created_at: str,
) -> dict[str, Any]:
    return {
        "id": survey_id,
        "question": question,
        "kind": kind,
        "options": options,
        "box_count": box_count,
        "status": "open",
        "created_at": created_at,
        "closed_at": None,
        "submission_count": 0,
        "last_submitted_at": None,
        "last_submission_id": None,
    }


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the Flask application."""

    cfg: dict[str, Any] = dict(test_config or {})
    cfg_given = test_config is not None

    if cfg_given and "ADMIN_KEY" in cfg:
        admin_key = str(cfg.get("ADMIN_KEY") or "").strip()
    else:
        admin_key = (os.getenv("ADMIN_KEY") or "").strip()
    if not admin_key:
        raise StartupError(
            "未配置 ADMIN_KEY。请在托管平台的环境变量中设置一个只有发布者知道的长随机口令"
            "（本地开发时也可以写在 .env 中）。"
        )
    if _is_placeholder_secret(admin_key, PLACEHOLDER_ADMIN_KEYS):
        raise StartupError(
            "ADMIN_KEY 仍是示例占位值。请在托管平台的环境变量中改成一个只有发布者知道的长随机口令；"
            "可用命令：python -c \"import secrets; print(secrets.token_urlsafe(24))\"。"
        )

    data_dir_value = (
        cfg.get("DATA_DIR")
        if cfg_given and cfg.get("DATA_DIR")
        else (os.getenv("DATA_DIR") or str(BASE_DIR / "data"))
    )
    data_dir = Path(data_dir_value).expanduser()
    if not data_dir.is_absolute():
        data_dir = (BASE_DIR / data_dir).resolve()
    else:
        data_dir = data_dir.resolve()

    if cfg_given and "PUBLIC_BASE_URL" in cfg:
        public_base_raw = cfg.get("PUBLIC_BASE_URL")
    else:
        public_base_raw = _public_base_from_environment()
    public_base_url = normalize_public_base_url(public_base_raw)

    if cfg_given and cfg.get("SECRET_KEY"):
        secret_key = str(cfg["SECRET_KEY"])
        generated_secret = False
    elif os.getenv("SECRET_KEY"):
        secret_key = str(os.getenv("SECRET_KEY"))
        generated_secret = False
    else:
        secret_key = secrets.token_hex(32)
        generated_secret = True
    if not generated_secret and _is_placeholder_secret(secret_key, PLACEHOLDER_SECRET_KEYS):
        raise StartupError(
            "SECRET_KEY 仍是示例占位值。请在托管平台的环境变量中改成另一个长随机串；"
            "可用命令：python -c \"import secrets; print(secrets.token_urlsafe(32))\"。"
        )

    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "classroom.db"

    app = Flask(
        __name__,
        static_folder=str(BASE_DIR / "static"),
        template_folder=str(BASE_DIR / "templates"),
    )
    app.json.ensure_ascii = False
    app.config.update(
        APP_NAME=APP_NAME,
        APP_TAGLINE=APP_TAGLINE,
        ADMIN_KEY=admin_key,
        SECRET_KEY=secret_key,
        DATA_DIR=str(data_dir),
        DB_PATH=str(db_path),
        PUBLIC_BASE_URL=public_base_url,
        SESSION_COOKIE_NAME="classroom_poll_admin",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=(
            bool(cfg["SESSION_COOKIE_SECURE"])
            if cfg_given and "SESSION_COOKIE_SECURE" in cfg
            else env_flag("COOKIE_SECURE", False)
        ),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
        SESSION_REFRESH_EACH_REQUEST=True,
        MAX_CONTENT_LENGTH=64 * 1024,
        MAX_OPTIONS=MAX_OPTIONS,
        QUESTION_MAX_LENGTH=QUESTION_MAX_LENGTH,
        OPTION_MAX_LENGTH=OPTION_MAX_LENGTH,
        TEXT_ANSWER_MAX_LENGTH=TEXT_ANSWER_MAX_LENGTH,
        MAX_TEXT_BOXES=MAX_TEXT_BOXES,
        MIN_TEXT_BOXES=MIN_TEXT_BOXES,
        GENERATED_SECRET=generated_secret,
        TESTING=bool(cfg.get("TESTING", False)),
    )
    for key, value in cfg.items():
        if key not in {"ADMIN_KEY", "SECRET_KEY", "DATA_DIR", "PUBLIC_BASE_URL"}:
            app.config[key] = value
    # DATA_DIR is derived above; never let a partial test config lose DB_PATH.
    app.config["DATA_DIR"] = str(data_dir)
    app.config["DB_PATH"] = str(db_path)

    init_db(db_path)
    # On a hosted platform DATA_DIR points to a persistent volume.  The
    # repository data/*.txt files are copied to that volume on first startup.
    analyzer = WordAnalyzer(data_dir, defaults_dir=BASE_DIR / "data")
    analyzer.ensure_resource_files()
    app.extensions["word_analyzer"] = analyzer
    app.extensions["analysis_cache"] = {}
    app.extensions["analysis_lock"] = threading.Lock()

    if len(admin_key) < 12:
        app.logger.warning(
            "ADMIN_KEY 较短。课堂使用建议使用 20 位以上的随机口令，避免被猜中。"
        )

    # ------------------------------------------------------------------
    # Request-scoped DB helpers and template helpers
    # ------------------------------------------------------------------
    @app.teardown_appcontext
    def close_db(exception=None):  # noqa: ANN001
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.context_processor
    def inject_template_helpers():
        def asset(filename: str) -> str:
            path = BASE_DIR / "static" / filename
            try:
                version = str(int(path.stat().st_mtime))
            except OSError:
                version = "0"
            return url_for("static", filename=filename, v=version)

        return {
            "asset": asset,
            "app_name": APP_NAME,
            "app_tagline": APP_TAGLINE,
            "kind_labels": KIND_LABELS,
        }

    # ------------------------------------------------------------------
    # Error handlers
    # ------------------------------------------------------------------
    @app.errorhandler(ApiError)
    def handle_api_error(error: ApiError):
        return _json_error(
            error.message, error.status, fields=error.fields, code=error.code
        )

    @app.errorhandler(404)
    def handle_404(error):  # noqa: ANN001
        if request.path.startswith("/api/"):
            return _json_error("接口不存在。", 404)
        return (
            render_template(
                "message.html",
                code="404",
                eyebrow="链接走丢了",
                title="没有找到这个页面",
                message="链接可能不完整，或者这份问卷已被删除。请向老师确认后再试。",
                tone="neutral",
            ),
            404,
        )

    @app.errorhandler(405)
    def handle_405(error):  # noqa: ANN001
        if request.path.startswith("/api/"):
            return _json_error("请求方式不正确。", 405)
        return (
            render_template(
                "message.html",
                code="405",
                eyebrow="方式不对",
                title="这个地址不支持当前访问方式",
                message="请从老师提供的链接打开页面。",
                tone="neutral",
            ),
            405,
        )

    @app.errorhandler(413)
    def handle_413(error):  # noqa: ANN001
        if request.path.startswith("/api/"):
            return _json_error("提交内容太长了，请精简后再试。", 413)
        return (
            render_template(
                "message.html",
                code="413",
                eyebrow="内容太长",
                title="提交内容超过了大小限制",
                message="请返回上一页，减少文字后再提交。",
                tone="warn",
            ),
            413,
        )

    @app.errorhandler(500)
    def handle_500(error):  # noqa: ANN001
        app.logger.exception("服务器内部错误")
        if request.path.startswith("/api/"):
            return _json_error("服务器暂时出错，请稍后再试。", 500)
        return (
            render_template(
                "message.html",
                code="500",
                eyebrow="服务器打了个盹",
                title="页面暂时无法打开",
                message="请稍后刷新重试。如果在上课期间出现，请老师检查程序窗口中的报错信息。",
                tone="warn",
            ),
            500,
        )

    @app.after_request
    def set_security_headers(response: Response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self' data:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'",
        )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    # ------------------------------------------------------------------
    # Public pages
    # ------------------------------------------------------------------
    @app.get("/")
    def home_page():
        return render_template("home.html")

    @app.get("/healthz")
    def healthz():
        return Response("ok", mimetype="text/plain")

    @app.get("/f/<survey_id>")
    def fill_page(survey_id: str):
        row = _fetch_survey_row(survey_id)
        if row is None:
            abort(404)
        survey = survey_from_row(row)
        return render_template(
            "survey.html",
            survey=survey,
            kind_label=KIND_LABELS[survey["kind"]],
            is_open=survey["status"] == "open",
            max_text_length=TEXT_ANSWER_MAX_LENGTH,
        )

    # ------------------------------------------------------------------
    # Admin entry / session
    # ------------------------------------------------------------------
    @app.get("/admin")
    def admin_page():
        if not _is_admin():
            return render_template("admin_login.html", error=None)
        boot = {
            "public_base_url": app.config["PUBLIC_BASE_URL"],
            "max_options": MAX_OPTIONS,
            "min_options": MIN_OPTIONS,
            "max_question_length": QUESTION_MAX_LENGTH,
            "max_option_length": OPTION_MAX_LENGTH,
            "max_text_length": TEXT_ANSWER_MAX_LENGTH,
            "min_text_boxes": MIN_TEXT_BOXES,
            "max_text_boxes": MAX_TEXT_BOXES,
        }
        return render_template("admin.html", boot=boot)

    @app.get("/admin/login")
    def admin_login_page():
        return redirect(url_for("admin_page"))

    @app.post("/admin/login")
    def admin_login():
        provided = request.form.get("key", "")
        expected = app.config["ADMIN_KEY"]
        if not provided or not _keys_match(provided, expected):
            return (
                render_template(
                    "admin_login.html",
                    error="口令不正确，请检查后重试。",
                ),
                401,
            )
        session.clear()
        session.permanent = True
        session["admin"] = _admin_session_value(expected)
        return redirect(url_for("admin_page"))

    @app.post("/api/admin/logout")
    def admin_logout():
        if request.headers.get("X-Requested-With") != "classroom-admin":
            return _json_error("请求来源校验失败，请刷新页面后再试。", 403)
        session.clear()
        return jsonify(ok=True)

    # ------------------------------------------------------------------
    # Admin API
    # ------------------------------------------------------------------
    @app.get("/api/admin/surveys")
    @admin_required
    def admin_list_surveys():
        rows = _get_db().execute(LIST_SQL).fetchall()
        return jsonify(ok=True, surveys=[survey_from_row(row) for row in rows])

    @app.post("/api/admin/surveys")
    def admin_create_survey():
        guard = _admin_write_guard()
        if guard is not None:
            return guard
        payload = _json_body()
        errors: dict[str, str] = {}

        kind = payload.get("kind")
        if kind not in KINDS:
            errors["kind"] = "请选择一种问题类型。"

        question_raw = payload.get("question")
        question = (
            _clean_single_line(question_raw) if isinstance(question_raw, str) else ""
        )
        if not question:
            errors["question"] = "请输入问题。"
        elif len(question) > QUESTION_MAX_LENGTH:
            errors["question"] = f"问题最多 {QUESTION_MAX_LENGTH} 个字。"

        box_count = 1
        if kind == "text":
            raw_box_count = payload.get("box_count", 1)
            try:
                if isinstance(raw_box_count, bool):
                    raise ValueError
                box_count = int(raw_box_count)
                if str(box_count) != str(raw_box_count).strip() and not isinstance(
                    raw_box_count, int
                ):
                    raise ValueError
            except (TypeError, ValueError):
                errors["box_count"] = "作答框数量必须是 1–5 的整数。"
            else:
                if not (MIN_TEXT_BOXES <= box_count <= MAX_TEXT_BOXES):
                    errors["box_count"] = "作答框数量必须是 1–5 的整数。"

        options: list[dict[str, str]] = []
        if kind in {"single", "multiple"}:
            raw_options = payload.get("options")
            if not isinstance(raw_options, list):
                errors["options"] = "请至少填写两个选项。"
            else:
                option_texts: list[str] = []
                for item in raw_options:
                    if not isinstance(item, str):
                        errors["options"] = "选项内容格式不正确。"
                        break
                    text = _clean_single_line(item)
                    if text:
                        option_texts.append(text)
                if "options" not in errors:
                    if not (MIN_OPTIONS <= len(option_texts) <= MAX_OPTIONS):
                        errors["options"] = (
                            f"请填写 {MIN_OPTIONS}–{MAX_OPTIONS} 个选项。"
                        )
                    elif any(len(text) > OPTION_MAX_LENGTH for text in option_texts):
                        errors["options"] = f"每个选项最多 {OPTION_MAX_LENGTH} 个字。"
                    else:
                        seen: set[str] = set()
                        for text in option_texts:
                            folded = text.casefold()
                            if folded in seen:
                                errors["options"] = "选项内容不能重复。"
                                break
                            seen.add(folded)
                if "options" not in errors:
                    options = [
                        {"id": chr(ord("a") + index), "text": text}
                        for index, text in enumerate(option_texts)
                    ]

        if errors:
            raise ApiError("请检查表单内容后再发布。", 400, fields=errors)

        db = _get_db()
        survey_id = new_survey_id(db)
        now = utc_now()
        db.execute(
            "INSERT INTO surveys "
            "(id, question, kind, options_json, box_count, status, created_at, closed_at) "
            "VALUES (?, ?, ?, ?, ?, 'open', ?, NULL)",
            (
                survey_id,
                question,
                kind,
                json.dumps(options, ensure_ascii=False, separators=(",", ":")),
                box_count if kind == "text" else 1,
                now,
            ),
        )
        summary = _summary_from_new_survey(
            survey_id,
            question,
            kind,
            options,
            box_count if kind == "text" else 1,
            now,
        )
        return jsonify(ok=True, survey=summary), 201

    @app.get("/api/admin/surveys/<survey_id>")
    @admin_required
    def admin_survey_detail(survey_id: str):
        row = _require_survey_row(survey_id)
        return jsonify(_build_detail(row))

    @app.post("/api/admin/surveys/<survey_id>/status")
    def admin_survey_status(survey_id: str):
        guard = _admin_write_guard()
        if guard is not None:
            return guard
        payload = _json_body()
        status = payload.get("status")
        if status not in {"open", "closed"}:
            raise ApiError("状态只能是开放或关闭。")
        db = _get_db()
        if _fetch_survey_row(survey_id) is None:
            raise ApiError("没有找到这份问卷，可能已被删除。", 404)
        if status == "closed":
            db.execute(
                "UPDATE surveys SET status = 'closed', closed_at = ? WHERE id = ?",
                (utc_now(), survey_id),
            )
        else:
            db.execute(
                "UPDATE surveys SET status = 'open', closed_at = NULL WHERE id = ?",
                (survey_id,),
            )
        return jsonify(ok=True, status=status)

    @app.delete("/api/admin/surveys/<survey_id>")
    def admin_delete_survey(survey_id: str):
        guard = _admin_write_guard()
        if guard is not None:
            return guard
        db = _get_db()
        if _fetch_survey_row(survey_id) is None:
            raise ApiError("没有找到这份问卷，可能已被删除。", 404)
        db.execute("DELETE FROM surveys WHERE id = ?", (survey_id,))
        with app.extensions["analysis_lock"]:
            app.extensions["analysis_cache"].pop(survey_id, None)
        return jsonify(ok=True)

    @app.get("/admin/qr/<survey_id>.<ext>")
    @admin_required
    def admin_qr(survey_id: str, ext: str):
        row = _fetch_survey_row(survey_id)
        if row is None:
            abort(404)
        if ext not in {"svg", "png"}:
            abort(404)
        base = app.config["PUBLIC_BASE_URL"]
        if not base:
            return Response(
                "尚未配置最终公网地址（PUBLIC_BASE_URL），暂时不能生成二维码。",
                status=409,
                mimetype="text/plain",
            )
        share_url = f"{base}/f/{survey_id}"
        qr = segno.make(share_url, error="m", micro=False)
        download = request.args.get("download") == "1"
        filename = f"classroom-poll-{survey_id}.{ext}"
        if ext == "svg":
            buffer = io.BytesIO()
            qr.save(
                buffer,
                kind="svg",
                scale=10,
                border=4,
                dark="#143a30",
                light="#ffffff",
                xmldecl=False,
                svgns=True,
                nl=False,
            )
            response = make_response(buffer.getvalue())
            response.mimetype = "image/svg+xml"
        else:
            buffer = io.BytesIO()
            qr.save(
                buffer,
                kind="png",
                scale=14,
                border=4,
                dark="#143a30",
                light="#ffffff",
            )
            response = make_response(buffer.getvalue())
            response.mimetype = "image/png"
        response.headers["Content-Disposition"] = (
            f'{"attachment" if download else "inline"}; filename="{filename}"'
        )
        return response

    # ------------------------------------------------------------------
    # Public submission API
    # ------------------------------------------------------------------
    @app.post("/api/surveys/<survey_id>/submissions")
    def submit_answer(survey_id: str):
        payload = _json_body()
        db = _get_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM surveys WHERE id = ?", (survey_id,)
            ).fetchone()
            if row is None:
                raise ApiError("没有找到这份问卷，可能已被删除。", 404)
            if row["status"] != "open":
                raise ApiError(
                    "问卷已关闭，无法继续提交。", 409, code="closed"
                )
            answers = _validate_submission(row, payload)
            now = utc_now()
            db.execute(
                "INSERT INTO submissions (survey_id, answers_json, submitted_at) "
                "VALUES (?, ?, ?)",
                (
                    survey_id,
                    json.dumps(answers, ensure_ascii=False, separators=(",", ":")),
                    now,
                ),
            )
            db.execute("COMMIT")
        except ApiError:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        return jsonify(ok=True, submitted_at=now), 201

    return app


def _startup_banner(app: Flask, host: str, port: int) -> str:
    local = f"http://{'127.0.0.1' if host in {'0.0.0.0', '::'} else host}:{port}"
    base = app.config["PUBLIC_BASE_URL"]
    lines = [
        "",
        "课堂快问已启动",
        f"本机访问: {local}/",
        f"本机发布入口: {local}/admin （首次打开后输入 ADMIN_KEY）",
    ]
    if base:
        lines.append(f"公网问卷地址前缀: {base}/f/<问卷短编号>")
        lines.append(f"公网发布入口: {base}/admin （首次打开后输入 ADMIN_KEY）")
    else:
        lines.append(
            "未配置 PUBLIC_BASE_URL：可以创建问卷，但暂时不能生成二维码。"
        )
        lines.append(
            "请在托管平台设置 PUBLIC_BASE_URL（或 Railway 的公开域名）并重启服务。"
        )
    if app.config.get("GENERATED_SECRET"):
        lines.append(
            "未设置 SECRET_KEY：本次会话密钥临时生成，重启后需要重新登录发布端。"
        )
    lines += [
        "按 Ctrl+C 停止服务。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    try:
        app = create_app()
        host = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
        port_raw = os.getenv("PORT", "8000").strip() or "8000"
        try:
            port = int(port_raw)
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            raise StartupError("PORT 必须是 1–65535 的整数。") from None
    except StartupError as exc:
        print(f"\n启动失败：{exc}\n", file=sys.stderr)
        return 1

    print(_startup_banner(app, host, port), flush=True)
    from waitress import serve

    try:
        serve(app, host=host, port=port, threads=8, channel_timeout=120)
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        print(f"\n无法监听 {host}:{port}：{exc}\n", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
