"""只用合成题和模拟连接验证盲评，不能访问真实服务。"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import compare_replies as cli

MODELS = ["模拟松鼠", "模拟海獭"]
HOST = "example.invalid"
ENDPOINT = f"https://{HOST}/v1/chat/completions"
DUMMY = "demo-only-test-value"
CASES = [
    {
        "id": "晚报题",
        "kind": "daily",
        "variant": "原稿",
        "system": "只写日报 JSON",
        "prompt": "群友甲发言七条",
    },
    {
        "id": "照片题",
        "kind": "chime",
        "variant": "旁听",
        "system": "不合适就只写 SKIP",
        "prompt": "群友乙：[图注：屋顶吹风]",
    },
    {
        "id": "晚报题",
        "kind": "daily",
        "variant": "改稿",
        "system": "称号里不要写数据",
        "prompt": "群友甲发言七条",
    },
]


def write_lines(path, records):
    # Windows PowerShell 5.1 用 UTF8 写文件时会带 BOM。
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in records),
        encoding="utf-8-sig",
    )


def sheet(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    result = {(row["case"], row["label"]): row for row in rows}
    if len(result) != len(rows):
        raise AssertionError("同题出现重复编号")
    return result


class CompareTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.cases, self.results, self.out = (
            root / "题目.jsonl",
            root / "答卷.jsonl",
            root / "盲评",
        )
        write_lines(self.cases, CASES)
        self.records = [
            {"id": case["id"], "variant": case["variant"], "model": model, "text": text}
            for case, answers in zip(
                CASES,
                [
                    ['{"people":[{"title":"金句王（7条）"}]}', "这份是散文"],
                    ["SKIP", "风会把帽子吹走呀！"],
                    ['{"people":[{"title":"接梗王"}]}', '{"people":[]}'],
                ],
            )
            for model, text in zip(MODELS, answers)
        ]
        self.connect = self.enterContext(patch.object(cli, "HTTPSConnection"))
        self.env = self.enterContext(patch.object(cli.os, "getenv", return_value=DUMMY))
        self.connection = self.connect.return_value
        self.response = self.connection.getresponse.return_value
        self.live = [
            "--models",
            *MODELS,
            "--endpoint",
            ENDPOINT,
            "--key-env",
            "TEST_KEY",
            "--max-calls",
            "6",
        ]

    def invoke(self, *args, expected=0):
        console = io.StringIO()
        with redirect_stdout(console), redirect_stderr(console):
            try:
                code = cli.main(
                    ["--cases", str(self.cases), "--out", str(self.out), *args]
                )
            except SystemExit as exc:
                code = exc.code
        log = console.getvalue()
        self.assertEqual(code, expected, log)
        for hidden in (HOST, DUMMY, CASES[0]["prompt"], *MODELS):
            self.assertNotIn(hidden, log)
        return log

    def test_dry_run_never_reads_credentials_writes_or_calls(self):
        self.assertIn("计划 6 次", self.invoke(*self.live))
        self.assertIn("实际调用 0 次", self.invoke("--dry-run"))
        self.invoke("--exec", *self.live, expected=2)
        self.invoke("--dry-run", "--execute", *self.live, expected=2)
        self.invoke("--results", str(self.results), "--execute", *self.live, expected=2)
        self.assertFalse(self.out.exists())
        self.env.assert_not_called()
        self.connect.assert_not_called()

    def test_import_joins_by_variant_and_blinds_both_models_and_prompts(self):
        write_lines(self.results, reversed(self.records))
        self.assertIn(
            "实际调用 0 次",
            self.invoke("--results", str(self.results), "--models", *MODELS),
        )
        self.env.assert_not_called()
        self.connect.assert_not_called()
        blind, key, metrics = [
            sheet(self.out / f"{name}.jsonl") for name in ("blind", "key", "metrics")
        ]
        self.assertEqual(len(key), 6)
        self.assertEqual(blind.keys(), key.keys())
        self.assertEqual(metrics.keys(), key.keys())
        expected = {
            (r["id"], r["variant"], r["model"]): r["text"] for r in self.records
        }
        for tag, row in key.items():
            text = expected.pop((row["id"], row["variant"], row["model"]))
            self.assertEqual(blind[tag]["text"], text)
            self.assertEqual(tag[0], "Q001" if row["id"] == "晚报题" else "Q002")
            self.assertEqual(set(blind[tag]), {"case", "label", "kind", "text"})
        self.assertFalse(expected)
        self.assertEqual(sum(m["skip"] for m in metrics.values()), 1)
        self.assertEqual(sum(m["structured_valid"] for m in metrics.values()), 5)
        self.assertEqual(sum(m["data_in_titles"] or 0 for m in metrics.values()), 1)
        md = (self.out / "blind.md").read_text(encoding="utf-8")
        self.assertEqual(md.count("\n## Q"), 2)
        self.assertEqual(md.count("\n### R"), 6)
        public = md + json.dumps(
            [*blind.values(), *metrics.values()], ensure_ascii=False
        )
        for hidden in (
            *MODELS,
            CASES[0]["id"],
            CASES[0]["system"],
            CASES[0]["prompt"],
            "原稿",
            "改稿",
        ):
            self.assertNotIn(hidden, public)
        self.invoke("--results", str(self.results), expected=2)
        self.assertEqual(key, sheet(self.out / "key.jsonl"))

    def test_untrusted_reply_is_indented_and_scrubbed(self):
        self.records[0]["text"] = (
            f"我是{MODELS[0]}\n```\n# 答案\n![图片]({ENDPOINT})\nBearer {DUMMY}"
        )
        write_lines(self.results, self.records)
        self.invoke("--results", str(self.results))
        for name in ("blind.md", "blind.jsonl"):
            data = (self.out / name).read_text(encoding="utf-8")
            for hidden in (HOST, DUMMY, *MODELS):
                self.assertNotIn(hidden, data)
        self.assertIn(
            "\n    # 答案", (self.out / "blind.md").read_text(encoding="utf-8")
        )

    def test_short_model_names_do_not_corrupt_skip_or_json_fields(self):
        write_lines(self.results, [dict(row, model="p") for row in self.records[::2]])
        self.invoke("--results", str(self.results))
        rows = sheet(self.out / "blind.jsonl")
        self.assertCountEqual(
            [row["text"] for row in rows.values()],
            [row["text"] for row in self.records[::2]],
        )

    def test_reject_invalid_inputs_before_creating_output(self):
        for rows in (
            [],
            CASES + [CASES[0]],
            [dict(CASES[0], kind="其他")],
            [dict(CASES[0], variant="")],
            [CASES[0], dict(CASES[2], kind="chime")],
            [dict(CASES[0], prompt=42)],
            [dict(CASES[0], prompt="字" * (cli.MAX_INPUT + 1))],
            [dict(CASES[0], id=ENDPOINT)],
        ):
            write_lines(self.cases, rows)
            self.invoke("--execute", *self.live, expected=2)
        self.cases.write_text('{"提示":"未结束', encoding="utf-8")
        self.invoke(expected=2)
        self.assertFalse(self.out.exists())
        self.env.assert_not_called()
        self.connect.assert_not_called()

    def test_incomplete_duplicate_or_foreign_results_are_rejected(self):
        for rows in (
            self.records[:-1],
            self.records + [self.records[0]],
            self.records[::2],
            [dict(self.records[0], variant="别的变体"), *self.records[1:]],
            [dict(self.records[0], text=None), *self.records[1:]],
        ):
            write_lines(self.results, rows)
            self.invoke("--results", str(self.results), "--models", *MODELS, expected=2)
        self.assertFalse(self.out.exists())
        self.env.assert_not_called()
        self.connect.assert_not_called()

    def test_all_network_gates_are_required_before_first_post(self):
        for start, end in ((0, 3), (3, 5), (5, 7), (7, 9)):
            self.invoke("--execute", *self.live[:start], *self.live[end:], expected=2)
        for cap in ("0", "5", str(cli.MAX_CALLS + 1), ENDPOINT):
            self.invoke("--execute", *self.live[:-1], cap, expected=2)
        for target in (
            ENDPOINT.replace("https:", "http:"),
            ENDPOINT.replace(HOST, f"{DUMMY}@{HOST}"),
            f"{ENDPOINT}?key={DUMMY}",
            f"{ENDPOINT}#片段",
            f"https://{HOST}",
        ):
            self.invoke("--execute", *self.live[:4], target, *self.live[5:], expected=2)
        self.invoke(
            "--execute", "--models", MODELS[0], MODELS[0], *self.live[3:], expected=2
        )
        self.env.assert_not_called()
        self.env.return_value = ""
        self.invoke("--execute", *self.live, expected=2)
        self.assertFalse(self.out.exists())
        self.env.return_value = DUMMY
        self.out.mkdir()
        self.invoke("--execute", *self.live, expected=2)
        self.connect.assert_not_called()

    def test_mocked_execution_uses_identical_frozen_messages_for_each_model(self):
        self.response.status = 200
        self.response.read.return_value = json.dumps(
            {"choices": [{"message": {"content": "模拟接话"}}]}
        ).encode()
        self.connection.request.side_effect = lambda *args: write_lines(self.cases, [])
        self.assertIn("可能收费", self.invoke("--execute", *self.live))
        self.env.assert_called_once_with("TEST_KEY", "")
        self.assertEqual(self.connection.request.call_count, 6)
        for call, (case, model) in zip(
            self.connection.request.call_args_list,
            ((c, m) for c in CASES for m in MODELS),
        ):
            method, path, body, headers = call.args
            self.assertEqual((method, path), ("POST", "/v1/chat/completions"))
            self.assertEqual(headers["Authorization"], "Bearer " + DUMMY)
            data = json.loads(body)
            self.assertEqual(data["model"], model)
            self.assertEqual(
                data["messages"],
                [
                    {"role": "system", "content": case["system"]},
                    {"role": "user", "content": case["prompt"]},
                ],
            )
            self.assertNotIn(DUMMY.encode(), body)
        self.assertEqual(len(sheet(self.out / "key.jsonl")), 6)
        for path in self.out.iterdir():
            for hidden in (HOST, DUMMY):
                self.assertNotIn(hidden, path.read_text(encoding="utf-8"))

    def test_no_redirect_retry_or_provider_details_on_failure(self):
        for status, body in (
            (302, b""),
            (429, b""),
            (200, OSError(f"{ENDPOINT} {DUMMY}")),
            (200, b"{}"),
            (200, json.dumps({"choices": [{"message": {"content": DUMMY}}]}).encode()),
            (200, b" " * (cli.MAX_RESPONSE + 1)),
        ):
            self.connection.reset_mock()
            self.response.status = status
            self.response.read.side_effect = [body]
            self.invoke("--execute", *self.live, expected=2)
            self.connection.request.assert_called_once()
            self.connection.close.assert_called_once()
            self.assertFalse(list(self.out.iterdir()))
            self.out.rmdir()

    def test_live_plugin_title_array(self):
        case = cli.Case(**CASES[0])
        ppl = [
            {
                "name": f"同学{i}",
                "user_id": str(i),
                "title": f"称号{i}",
                "mbti": "ISFP",
                "reason": f"我看回复占比0.{i}",
            }
            for i in range(1, 4)
        ]
        marks = cli.metrics(case, json.dumps(ppl))
        self.assertTrue(marks["structured_valid"])
        self.assertEqual(marks["person_titles"], 3)
        self.assertEqual(marks["decimal_in_reason"], 3)
        self.assertEqual(marks["same_opening_max"], 3)
        self.assertFalse(cli.metrics(case, '[{"name":"甲"}]')["structured_valid"])

    def test_metrics_distinguish_title_data_from_evidence_and_topic(self):
        case = cli.Case(**CASES[0])
        data = {
            "people": [
                {"title": "接梗王", "reason": "发了7条"},
                {"title": "二次元"},
                {"title": "夜聊三十句"},
            ],
            "topics": [{"title": "七点集合，8人到场"}],
        }
        result = cli.metrics(case, json.dumps(data, ensure_ascii=False))
        self.assertTrue(result["structured_valid"])
        self.assertEqual((result["person_titles"], result["data_in_titles"]), (3, 1))
        for text in (
            "散文",
            "[]",
            "{}",
            '{"people":[{}]}',
            '{"people":"缺少列表"}',
            '{"人数":NaN}',
            '{"人数":1,"人数":2}',
        ):
            metric = cli.metrics(case, text)
            self.assertFalse(metric["structured_valid"])
            self.assertIsNone(metric["data_in_titles"])

    def test_skip_and_repetition_are_separate_from_shape(self):
        case = cli.Case(**CASES[1])
        skip = cli.metrics(case, "  SKIP\n")
        self.assertTrue(skip["skip"] and skip["structured_valid"])
        self.assertIsNone(skip["person_titles"])
        for text in ("", "说完了 SKIP", "SKIP。", "两\n行", "字" * 86):
            result = cli.metrics(case, text)
            self.assertFalse(result["skip"] or result["structured_valid"])
        self.assertEqual(cli.metrics(case, "屋顶，吹风！")["prompt_overlap_4gram"], 1.0)
        self.assertEqual(cli.metrics(case, "屋顶吹风，屋顶吹风。")["repeat_4gram"], 0.2)


if __name__ == "__main__":
    unittest.main()
