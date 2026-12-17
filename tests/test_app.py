"""Backend tests for 课堂快问.

Run with:
    python -m unittest discover -s tests -v
These tests use Flask's test client; no browser is required.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from app import StartupError, create_app
from text_analysis import WordAnalyzer

ADMIN_KEY = "test-admin-key-123456"
PUBLIC_BASE = "https://classroom-test.up.railway.app"
ADMIN_HEADERS = {"X-Requested-With": "classroom-admin"}
BASE_DIR = Path(__file__).resolve().parent.parent


class ClassroomPollTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="classroom-poll-test-")
        self.data_dir = Path(self.temp_dir.name)
        self.app = create_app(
            {
                "TESTING": True,
                "ADMIN_KEY": ADMIN_KEY,
                "SECRET_KEY": "test-secret-key-for-unit-tests-only",
                "DATA_DIR": str(self.data_dir),
                "PUBLIC_BASE_URL": PUBLIC_BASE,
                "SESSION_COOKIE_SECURE": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def login(self, client=None) -> None:
        client = client or self.client
        page = client.get("/admin")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("进入发布台", html)
        self.assertNotIn(ADMIN_KEY, html)
        response = client.post("/admin/login", data={"key": ADMIN_KEY})
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/admin"))
        admin_page = client.get("/admin")
        self.assertEqual(admin_page.status_code, 200)
        self.assertIn("发布者界面", admin_page.get_data(as_text=True))
        self.assertNotIn(ADMIN_KEY, admin_page.get_data(as_text=True))

    def create_survey(self, payload: dict):
        response = self.client.post(
            "/api/admin/surveys", json=payload, headers=ADMIN_HEADERS
        )
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        return response.get_json()["survey"]

    def submit(self, survey_id: str, payload: dict):
        return self.client.post(f"/api/surveys/{survey_id}/submissions", json=payload)

    def detail(self, survey_id: str) -> dict:
        response = self.client.get(f"/api/admin/surveys/{survey_id}")
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    # ------------------------------------------------------------------
    # fixed admin entry and permission: first visit asks for ADMIN_KEY
    # ------------------------------------------------------------------
    def test_fixed_admin_entry_asks_for_password_before_showing_admin(self) -> None:
        page = self.client.get("/admin")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("进入发布台", html)
        self.assertIn('name="key"', html)
        self.assertIn('action="/admin/login"', html)
        self.assertNotIn(ADMIN_KEY, html)
        self.assertNotIn("发布者界面", html)

        self.assertEqual(self.client.get("/api/admin/surveys").status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertNotIn(b"/admin", self.client.get("/").data)

        # Query-string keys are intentionally no longer accepted; the fixed
        # entry is /admin and the key is entered once in the form.
        self.assertEqual(
            self.client.get(f"/admin?key={ADMIN_KEY}").status_code, 200
        )
        self.assertEqual(self.client.get("/api/admin/surveys").status_code, 401)

        wrong = self.client.post("/admin/login", data={"key": "wrong"})
        self.assertEqual(wrong.status_code, 401)
        self.assertIn("口令不正确", wrong.get_data(as_text=True))
        self.assertEqual(self.client.get("/api/admin/surveys").status_code, 401)

        # A non-ASCII wrong key must not crash timing-safe comparison.
        wrong_unicode = self.client.post(
            "/admin/login", data={"key": "不是正确口令"}
        )
        self.assertEqual(wrong_unicode.status_code, 401)

        self.login()
        self.assertEqual(self.client.get("/api/admin/surveys").status_code, 200)
        self.assertEqual(
            self.client.get("/admin/qr/not-a-survey.svg").status_code, 404
        )

    def test_logout_clears_session(self) -> None:
        self.login()
        response = self.client.post("/api/admin/logout", headers=ADMIN_HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/api/admin/surveys").status_code, 401)
        self.assertIn(
            "进入发布台", self.client.get("/admin").get_data(as_text=True)
        )

    def test_writes_require_custom_header(self) -> None:
        self.login()
        payload = {"question": "喜欢哪一项？", "kind": "single", "options": ["A", "B"]}
        response = self.client.post("/api/admin/surveys", json=payload)
        self.assertEqual(response.status_code, 403)

        survey = self.create_survey(payload)
        response = self.client.post(
            f"/api/admin/surveys/{survey['id']}/status",
            json={"status": "closed"},
        )
        self.assertEqual(response.status_code, 403)

    def test_placeholder_secrets_are_rejected(self) -> None:
        base_config = {
            "TESTING": True,
            "DATA_DIR": str(self.data_dir),
            "PUBLIC_BASE_URL": PUBLIC_BASE,
            "SESSION_COOKIE_SECURE": False,
        }
        with self.assertRaises(StartupError):
            create_app(
                {
                    **base_config,
                    "ADMIN_KEY": "请替换成你自己的长随机口令",
                    "SECRET_KEY": "a-valid-long-secret-key-0123456789",
                }
            )
        with self.assertRaises(StartupError):
            create_app(
                {
                    **base_config,
                    "ADMIN_KEY": "a-valid-long-admin-key-0123456789",
                    "SECRET_KEY": "请替换成另一个长随机串",
                }
            )

    def test_railway_public_domain_is_used_and_repo_word_files_are_copied(self) -> None:
        env_names = ("PUBLIC_BASE_URL", "RAILWAY_PUBLIC_DOMAIN", "RENDER_EXTERNAL_URL")
        saved = {name: os.environ.get(name) for name in env_names}
        temp = tempfile.TemporaryDirectory(prefix="classroom-poll-railway-")
        self.addCleanup(temp.cleanup)
        try:
            for name in env_names:
                os.environ.pop(name, None)
            os.environ["RAILWAY_PUBLIC_DOMAIN"] = "my-classroom.up.railway.app"
            app = create_app(
                {
                    "TESTING": True,
                    "ADMIN_KEY": ADMIN_KEY,
                    "SECRET_KEY": "test-secret-key-for-unit-tests-only",
                    "DATA_DIR": temp.name,
                    "SESSION_COOKIE_SECURE": False,
                }
            )
            self.assertEqual(
                app.config["PUBLIC_BASE_URL"],
                "https://my-classroom.up.railway.app",
            )
            copied = Path(temp.name) / "custom_words.txt"
            self.assertTrue(copied.exists())
            self.assertIn("机器学习", copied.read_text(encoding="utf-8"))
        finally:
            for name, value in saved.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    # ------------------------------------------------------------------
    # validation
    # ------------------------------------------------------------------
    def test_create_survey_validation(self) -> None:
        self.login()

        def post(payload):
            return self.client.post(
                "/api/admin/surveys", json=payload, headers=ADMIN_HEADERS
            )

        response = post({"question": " ", "kind": "text", "box_count": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("question", response.get_json()["fields"])

        response = post({"question": "几个框？", "kind": "text", "box_count": 6})
        self.assertEqual(response.status_code, 400)
        self.assertIn("box_count", response.get_json()["fields"])

        response = post({"question": "几个框？", "kind": "text", "box_count": 0})
        self.assertEqual(response.status_code, 400)

        response = post({"question": "选一个", "kind": "single", "options": ["只有一个"]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("options", response.get_json()["fields"])

        response = post({"question": "选一个", "kind": "single", "options": ["A", "a"]})
        self.assertEqual(response.status_code, 400)
        self.assertIn("重复", response.get_json()["fields"]["options"])

        response = post({"question": "未知类型", "kind": "rating", "options": []})
        self.assertEqual(response.status_code, 400)
        self.assertIn("kind", response.get_json()["fields"])

        response = post(
            {
                "question": "太多选项",
                "kind": "multiple",
                "options": [str(index) for index in range(11)],
            }
        )
        self.assertEqual(response.status_code, 400)

    # ------------------------------------------------------------------
    # open text flow, phrase cloud, repeat submissions and closing
    # ------------------------------------------------------------------
    def test_text_flow_phrase_cloud_close_reopen_and_persistence(self) -> None:
        self.login()
        survey = self.create_survey(
            {
                "question": "用一个词或一句话形容今天的信息技术课",
                "kind": "text",
                "box_count": 2,
            }
        )
        survey_id = survey["id"]
        self.assertEqual(survey["box_count"], 2)
        self.assertEqual(survey["status"], "open")
        self.assertEqual(len(survey_id), 8)

        fill_page = self.client.get(f"/f/{survey_id}")
        self.assertEqual(fill_page.status_code, 200)
        html = fill_page.get_data(as_text=True)
        self.assertIn("用一个词或一句话形容今天的信息技术课", html)
        self.assertIn('id="textBox0"', html)
        self.assertIn('id="textBox1"', html)
        self.assertNotIn("/admin", html)
        self.assertNotIn(ADMIN_KEY, html)

        first = self.submit(
            survey_id,
            {"boxes": ["我喜欢人工智能和机器学习", "人工智能正在改变世界"]},
        )
        self.assertEqual(first.status_code, 201, first.get_data(as_text=True))
        # No anti-repeat rule: the same browser/session may submit again.
        second = self.submit(
            survey_id,
            {"boxes": ["机器学习真的很有趣", "   "]},
        )
        self.assertEqual(second.status_code, 201, second.get_data(as_text=True))
        third = self.submit(
            survey_id,
            {"boxes": ["  数据  分析  和  可视化", "人工智能 帮助 数据分析"]},
        )
        self.assertEqual(third.status_code, 201, third.get_data(as_text=True))

        detail = self.detail(survey_id)
        stats = detail["stats"]
        self.assertEqual(stats["total"], 3)
        self.assertEqual(len(stats["boxes"]), 2)
        self.assertEqual(stats["boxes"][0]["count"], 3)
        self.assertEqual(stats["boxes"][1]["count"], 2)
        self.assertEqual(stats["boxes"][1]["empty"], 1)
        self.assertEqual(stats["answers_analysed"], 5)

        # Every short answer is kept as a complete cloud entry; nothing is
        # chopped into separate keyword tokens.
        words = {item["name"]: item["value"] for item in stats["words"]}
        self.assertEqual(
            words,
            {
                "我喜欢人工智能和机器学习": 1,
                "人工智能正在改变世界": 1,
                "机器学习真的很有趣": 1,
                "数据分析和可视化": 1,
                "人工智能帮助数据分析": 1,
            },
        )
        self.assertNotIn("人工智能", words)
        self.assertNotIn("机器学习", words)
        self.assertEqual(stats["word_token_total"], 5)
        for phrase in words:
            self.assertLessEqual(len(phrase), 16)
            self.assertGreaterEqual(len(phrase), 2)
        self.assertEqual(detail["share"]["url"], f"{PUBLIC_BASE}/f/{survey_id}")

        # Raw answers keep their original spacing and newest-first order.
        self.assertEqual(stats["boxes"][0]["answers"][0]["text"], "数据  分析  和  可视化")
        self.assertEqual(stats["boxes"][0]["answers"][1]["text"], "机器学习真的很有趣")

        # Invalid submissions are rejected without changing totals.
        self.assertEqual(self.submit(survey_id, {"boxes": ["", ""]}).status_code, 400)
        self.assertEqual(
            self.submit(survey_id, {"boxes": ["只有一格"]}).status_code, 400
        )
        self.assertEqual(
            self.submit(survey_id, {"boxes": ["超" * 201, ""]}).status_code, 400
        )
        self.assertEqual(self.detail(survey_id)["stats"]["total"], 3)

        # QR endpoints are admin-only and use the public fill URL.
        self.assertEqual(self.client.get(f"/admin/qr/{survey_id}.svg").status_code, 200)
        png = self.client.get(f"/admin/qr/{survey_id}.png?download=1")
        self.assertEqual(png.status_code, 200)
        self.assertEqual(png.mimetype, "image/png")
        self.assertTrue(png.data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertIn("attachment", png.headers["Content-Disposition"])
        svg = self.client.get(f"/admin/qr/{survey_id}.svg")
        self.assertEqual(svg.mimetype, "image/svg+xml")
        self.assertIn(b"<svg", svg.data)

        # Close and reopen.
        closed = self.client.post(
            f"/api/admin/surveys/{survey_id}/status",
            json={"status": "closed"},
            headers=ADMIN_HEADERS,
        )
        self.assertEqual(closed.status_code, 200)
        closed_page = self.client.get(f"/f/{survey_id}")
        self.assertIn("这份问卷已经关闭", closed_page.get_data(as_text=True))
        blocked = self.submit(survey_id, {"boxes": ["还想再说一句", ""]})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.get_json()["code"], "closed")

        reopened = self.client.post(
            f"/api/admin/surveys/{survey_id}/status",
            json={"status": "open"},
            headers=ADMIN_HEADERS,
        )
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(
            self.submit(survey_id, {"boxes": ["重新开放后的回答", ""]}).status_code,
            201,
        )

        # Recreate the app against the same data directory: the volume/DB
        # contents persist across restarts.
        fresh = create_app(
            {
                "TESTING": True,
                "ADMIN_KEY": ADMIN_KEY,
                "SECRET_KEY": "test-secret-key-for-unit-tests-only",
                "DATA_DIR": str(self.data_dir),
                "PUBLIC_BASE_URL": PUBLIC_BASE,
                "SESSION_COOKIE_SECURE": False,
            }
        ).test_client()
        self.login(fresh)
        persisted = fresh.get(f"/api/admin/surveys/{survey_id}").get_json()
        self.assertEqual(persisted["stats"]["total"], 4)

        # Delete removes the survey and its answers.
        deleted = self.client.delete(
            f"/api/admin/surveys/{survey_id}", headers=ADMIN_HEADERS
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get(f"/f/{survey_id}").status_code, 404)
        self.assertEqual(
            self.client.get(f"/api/admin/surveys/{survey_id}").status_code, 404
        )
        self.assertEqual(self.client.get("/api/admin/surveys").get_json()["surveys"], [])

    def test_public_page_escapes_question_and_option_text(self) -> None:
        self.login()
        question = "你看到 <script>alert('q')</script> 会想到什么？"
        option_a = "A <img src=x onerror=alert(1)>"
        option_b = "B & \"引号\""
        survey = self.create_survey(
            {
                "question": question,
                "kind": "single",
                "options": [option_a, option_b],
            }
        )
        html = self.client.get(f"/f/{survey['id']}").get_data(as_text=True)
        self.assertNotIn("<script>alert('q')</script>", html)
        self.assertNotIn("<img src=x onerror=alert(1)>", html)
        self.assertIn("&lt;script&gt;alert(&#39;q&#39;)&lt;/script&gt;", html)
        self.assertIn("A &lt;img src=x onerror=alert(1)&gt;", html)

    # ------------------------------------------------------------------
    # choice flows
    # ------------------------------------------------------------------
    def test_single_and_multiple_choice_statistics(self) -> None:
        self.login()

        single = self.create_survey(
            {
                "question": "你最喜欢哪种课堂活动？",
                "kind": "single",
                "options": ["小组讨论", "上台展示", "安静阅读"],
            }
        )
        sid = single["id"]
        self.assertEqual([item["id"] for item in single["options"]], ["a", "b", "c"])
        self.assertEqual(self.submit(sid, {"option_id": "a"}).status_code, 201)
        self.assertEqual(self.submit(sid, {"option_id": "a"}).status_code, 201)
        self.assertEqual(self.submit(sid, {"option_id": "b"}).status_code, 201)
        self.assertEqual(self.submit(sid, {"option_id": "z"}).status_code, 400)
        self.assertEqual(self.submit(sid, {}).status_code, 400)
        self.assertEqual(self.submit(sid, {"option_ids": ["a"]}).status_code, 400)

        detail = self.detail(sid)
        options = detail["stats"]["options"]
        self.assertEqual(detail["stats"]["total"], 3)
        self.assertEqual([item["count"] for item in options], [2, 1, 0])
        self.assertEqual([item["percent"] for item in options], [66.7, 33.3, 0.0])
        self.assertEqual(detail["stats"]["selection_total"], 3)

        multiple = self.create_survey(
            {
                "question": "你希望课堂增加什么？",
                "kind": "multiple",
                "options": ["更多例子", "更多练习", "更多讨论", "更多视频"],
            }
        )
        mid = multiple["id"]
        self.assertEqual(self.submit(mid, {"option_ids": ["a", "c"]}).status_code, 201)
        self.assertEqual(
            self.submit(mid, {"option_ids": ["a", "b", "b"]}).status_code, 201
        )
        self.assertEqual(self.submit(mid, {"option_ids": ["b"]}).status_code, 201)
        self.assertEqual(self.submit(mid, {"option_ids": []}).status_code, 400)
        self.assertEqual(self.submit(mid, {"option_ids": ["nope"]}).status_code, 400)
        self.assertEqual(self.submit(mid, {"option_id": "a"}).status_code, 400)

        mdetail = self.detail(mid)
        moptions = {item["id"]: item for item in mdetail["stats"]["options"]}
        self.assertEqual(mdetail["stats"]["total"], 3)
        self.assertEqual(moptions["a"]["count"], 2)
        self.assertEqual(moptions["b"]["count"], 2)
        self.assertEqual(moptions["c"]["count"], 1)
        self.assertEqual(moptions["d"]["count"], 0)
        self.assertEqual(moptions["a"]["percent"], 66.7)
        self.assertEqual(mdetail["stats"]["selection_total"], 5)

        # Malformed / oversized requests stay inside the API contract.
        bad_json = self.client.post(
            f"/api/surveys/{mid}/submissions",
            data="not json",
            content_type="application/json",
        )
        self.assertEqual(bad_json.status_code, 400)
        too_large = self.client.post(
            f"/api/surveys/{mid}/submissions",
            data=b"x" * (70 * 1024),
            content_type="application/json",
        )
        self.assertEqual(too_large.status_code, 413)
        self.assertEqual(
            self.client.post("/api/surveys/nope/submissions", json={}).status_code, 404
        )

    def test_qr_is_blocked_until_public_base_url_is_configured(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="classroom-poll-no-base-")
        self.addCleanup(temp.cleanup)
        client = create_app(
            {
                "TESTING": True,
                "ADMIN_KEY": ADMIN_KEY,
                "SECRET_KEY": "test-secret-key-for-unit-tests-only",
                "DATA_DIR": temp.name,
                "PUBLIC_BASE_URL": "",
                "SESSION_COOKIE_SECURE": False,
            }
        ).test_client()
        self.login(client)
        response = client.post(
            "/api/admin/surveys",
            json={"question": "没有公网地址时", "kind": "text", "box_count": 1},
            headers=ADMIN_HEADERS,
        )
        survey = response.get_json()["survey"]
        detail = client.get(f"/api/admin/surveys/{survey['id']}").get_json()
        self.assertIsNone(detail["share"]["url"])
        self.assertEqual(client.get(f"/admin/qr/{survey['id']}.svg").status_code, 409)

        # The QR rail itself is drawn by JavaScript; the boot config and the
        # create-form notice are what the server can be tested for here.
        admin_html = client.get("/admin").get_data(as_text=True)
        self.assertIn('"public_base_url": null', admin_html)
        self.assertIn("还差一个最终公网地址", admin_html)


class WordCloudPhraseTestCase(unittest.TestCase):
    """Unit tests for the phrase-first word-cloud strategy."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="classroom-poll-words-")
        self.data_dir = Path(self.temp_dir.name)
        self.analyzer = WordAnalyzer(self.data_dir, defaults_dir=BASE_DIR / "data")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _names(self, texts: list[str]) -> list[str]:
        return [item["name"] for item in self.analyzer.analyze(texts, limit=80)]

    def test_short_answers_are_kept_whole_and_normalized(self) -> None:
        result = self.analyzer.analyze(
            ["人工智能", " 人工智能！！", "人工 智能", "人工智能，", "AI", "ai"],
            limit=80,
        )
        counts = {item["name"]: item["value"] for item in result}
        self.assertEqual(counts["人工智能"], 4)
        self.assertEqual(counts["ai"], 2)
        self.assertCountEqual(counts, ["人工智能", "ai"])

    def test_short_sentences_are_not_broken_into_keywords(self) -> None:
        names = self._names(["我喜欢人工智能和机器学习", "人工智能正在改变世界"])
        self.assertCountEqual(
            names,
            ["我喜欢人工智能和机器学习", "人工智能正在改变世界"],
        )
        self.assertNotIn("人工智能", names)
        self.assertNotIn("机器学习", names)
        self.assertTrue(all(len(name) <= 16 for name in names))

    def test_filler_only_answers_are_ignored(self) -> None:
        names = self._names(["不知道", "我觉得", "的", "和", "，。！", "😂", "", "   "])
        self.assertEqual(names, [])

    def test_overlong_answers_split_with_length_cap_and_no_one_char_fragments(self) -> None:
        long_text = (
            "这是一个非常非常长的句子用来测试切分功能是否能够遵守长度上限"
            "并且不产生单字碎片"
        )
        names = self._names([long_text])
        self.assertGreaterEqual(len(names), 2)
        self.assertTrue(all(2 <= len(name) <= 16 for name in names), names)
        self.assertTrue(any(len(name) >= 8 for name in names), names)
        self.assertTrue(all(not any(ch in "，。！？；：、,.!?;:" for ch in name) for name in names))

    def test_long_answer_punctuation_is_a_split_boundary(self) -> None:
        names = self._names(
            ["第一部分内容非常长需要切分处理，第二部分也同样需要切分处理并且还要更长一些"]
        )
        self.assertTrue(all(2 <= len(name) <= 16 for name in names), names)
        self.assertTrue(all("，" not in name for name in names), names)
        self.assertIn("切分", "".join(names))

    def test_extra_stopwords_filter_only_exact_whole_entries(self) -> None:
        self.analyzer.ensure_resource_files()
        (self.data_dir / "extra_stopwords.txt").write_text(
            "人工智能\n", encoding="utf-8"
        )
        names = self._names(["人工智能", "人工智能很有用", "人工智能和机器学习"])
        self.assertNotIn("人工智能", names)
        self.assertIn("人工智能很有用", names)
        self.assertIn("人工智能和机器学习", names)

    def test_english_spaces_are_preserved_and_case_is_normalized(self) -> None:
        result = self.analyzer.analyze(
            ["Machine learning", "machine   learning", "MACHINE LEARNING"], limit=20
        )
        self.assertEqual(result, [{"name": "machine learning", "value": 3}])

    def test_default_dictionary_files_are_copied_into_data_dir(self) -> None:
        self.analyzer.ensure_resource_files()
        custom = (self.data_dir / "custom_words.txt").read_text(encoding="utf-8")
        self.assertIn("机器学习", custom)
        self.assertIn("整条忽略", (self.data_dir / "extra_stopwords.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
