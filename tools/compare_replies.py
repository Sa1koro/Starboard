"""用同一批冻结的日报和图注接话提示做盲评。默认只核对计划。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from contextlib import closing
from http.client import HTTPSConnection
from pathlib import Path
from random import SystemRandom
from typing import NamedTuple
from urllib.parse import urlsplit

MAX_ROWS, MAX_MODELS, MAX_CALLS = 128, 12, 128
MAX_FILE, MAX_RESPONSE = 16 * 1024 * 1024, 1024 * 1024
MAX_INPUT, MAX_TEXT = 65_536, 32_768
PRIVATE = re.compile(
    r"(?i)(?:https?://|www\.)[^\s\"'<>]+|(?:\bBearer\s+|\bsk-)[a-z0-9._~+/=-]+"
)
TITLE_DATA = re.compile(
    r"\d|[%％]|占比|发言数|消息数|百分之|[零〇一二两三四五六七八九十百千万]{1,10}(?:条|次(?!元)|句|张|字|小时|分钟|秒|点钟|成)"
)


class Problem(Exception):
    """只用不含输入内容、路径或服务商详情的提示。"""


class Case(NamedTuple):
    id: str
    kind: str
    variant: str
    system: str
    prompt: str


def local_path(path):
    if str(path).startswith(("\\\\", "//")):
        raise Problem("请使用本机路径。")
    return path


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def reject_constant(_):
    # Python's default JSON decoder also accepts NaN and Infinity.
    raise ValueError


def rows(path, fields, limit):
    if not local_path(path).is_file():
        raise Problem("找不到本机输入文件。")
    with path.open("rb") as source:
        raw = source.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE:
        raise Problem("输入文件超过 16 MiB。")
    count = 0
    for number, line in enumerate(raw.decode("utf-8-sig").split("\n"), 1):
        if not line.strip():
            continue
        count += 1
        if count > limit:
            raise Problem(f"输入记录超过 {limit} 行。")
        try:
            item = json.loads(line, object_pairs_hook=unique_fields)
            if not isinstance(item, dict) or item.keys() != set(fields):
                raise ValueError
            for value in item.values():
                if not isinstance(value, str):
                    raise TypeError
                value.encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            raise Problem(f"第 {number} 行 JSON 或字符串字段不符合约定。") from None
        yield item
    if not count:
        raise Problem("输入文件没有记录。")


def check_name(name):
    if not (0 < len(name) <= 128 and name.isprintable() and name == name.strip()):
        raise Problem("题号、变体和模型名应为 1 到 128 个可打印字符，首尾不能有空格。")
    if "://" in name or PRIVATE.search(name):
        raise Problem("不要把网址或密钥用作标识。")


def load_cases(path):
    cases, kinds = {}, {}
    for row in rows(path, Case._fields, MAX_ROWS):
        case = Case(**row)
        check_name(case.id)
        check_name(case.variant)
        if (
            case.kind not in ("daily", "chime")
            or kinds.setdefault(case.id, case.kind) != case.kind
        ):
            raise Problem("同一题只能有一种 kind，取 daily 或 chime。")
        if not case.prompt.strip() or len(case.system) + len(case.prompt) > MAX_INPUT:
            raise Problem(f"prompt 不能为空，合计输入不能超过 {MAX_INPUT} 字符。")
        pair = case.id, case.variant
        if pair in cases:
            raise Problem("题号与变体组合重复。")
        cases[pair] = case
    return cases


def check_models(models):
    if len(models) > MAX_MODELS or len(set(models)) != len(models):
        raise Problem(f"最多指定 {MAX_MODELS} 个模型，不能重复。")
    for model in models:
        check_name(model)


def load_results(path, cases, expected):
    replies, models = {}, set()
    for row in rows(path, ("id", "variant", "model", "text"), len(cases) * MAX_MODELS):
        pair = row["id"], row["variant"]
        model = row["model"]
        cell = (*pair, model)
        if pair not in cases or cell in replies:
            raise Problem("结果引用了未知题目、未知变体或重复的模型答卷。")
        if len(row["text"]) > MAX_TEXT:
            raise Problem(f"单条答复不能超过 {MAX_TEXT} 字符。")
        models.add(model)
        replies[cell] = row["text"]
    check_models(models)
    if (expected and set(expected) != models) or len(replies) != len(cases) * len(
        models
    ):
        raise Problem("结果矩阵不完整或模型集合不匹配。每个模型应答完所有题目和变体。")
    return replies, sorted(models)


def grams(text):
    clean = re.sub(r"[\W_]+", "", text.casefold())
    return [clean[i : i + 4] for i in range(len(clean) - 3)]


def daily_structure(text):
    try:
        report = json.loads(
            text, object_pairs_hook=unique_fields, parse_constant=reject_constant
        )
    except (ValueError, RecursionError):
        return False, None
    # The daily-analysis user title step returns a bare array. Full report
    # exports wrap it in an object. Keep the stricter shape for bare arrays.
    if isinstance(report, list) and report:
        fields = ("name", "user_id", "title", "mbti", "reason")
        if not all(
            isinstance(p, dict)
            and all(isinstance(p.get(k), str) and p[k].strip() for k in fields)
            for p in report
        ):
            return False, None
        report = {"titles": report}
    if not isinstance(report, dict) or not report:
        return False, None
    titles = None
    for field in ("people", "persons", "members", "awards", "person_titles", "titles"):
        if field not in report:
            continue
        people = report[field]
        if not isinstance(people, list):
            return False, None
        if titles is None:
            titles = []
        for person in people:
            title = person.get("title") if isinstance(person, dict) else None
            if not isinstance(title, str) or not title.strip():
                return False, None
            titles.append(title)
    return True, titles


def metrics(case, text):
    reply = text.strip()
    skip = reply == "SKIP"
    words = [] if skip else grams(reply)
    source = set(grams(case.prompt)) if words else set()
    titles = None
    if case.kind == "daily":
        valid, titles = daily_structure(reply)
    else:
        valid = skip or (
            0 < len(reply) <= 85
            and len(reply.splitlines()) == 1
            and "SKIP" not in reply.upper()
        )
    reasons = []
    if titles:
        doc = json.loads(reply)
        people = (
            doc
            if isinstance(doc, list)
            else [
                person
                for field in (
                    "people",
                    "persons",
                    "members",
                    "awards",
                    "person_titles",
                    "titles",
                )
                for person in doc.get(field, [])
            ]
        )
        reasons = [
            p["reason"].strip()
            for p in people
            if isinstance(p.get("reason"), str) and p["reason"].strip()
        ]
    return {
        "reason_count": len(reasons),
        "same_opening_max": max(Counter(r[:2] for r in reasons).values(), default=0),
        "reason_mean_chars": round(sum(map(len, reasons)) / len(reasons), 1)
        if reasons
        else None,
        "decimal_in_reason": sum(bool(re.search(r"\d+\.\d+", r)) for r in reasons),
        "chars": len(reply),
        "skip": skip,
        "structured_valid": valid,
        "repeat_4gram": round((len(words) - len(set(words))) / max(1, len(words)), 4),
        "prompt_overlap_4gram": round(
            sum(w in source for w in words) / max(1, len(words)), 4
        ),
        "person_titles": None if titles is None else len(titles),
        "data_in_titles": None
        if titles is None
        else sum(bool(TITLE_DATA.search(t)) for t in titles),
    }


def publish(folder, cases, replies, models):
    groups = defaultdict(list)
    for pair, case in cases.items():
        for model in models:
            groups[case.id].append((case, model, replies[(*pair, model)]))
    names = "|".join(map(re.escape, sorted(models, key=len, reverse=True)))
    # Keep short model aliases from corrupting JSON fields or the SKIP signal.
    model_names = re.compile(rf"(?<![a-z0-9_])(?:{names})(?![a-z0-9_])", re.IGNORECASE)
    rng = SystemRandom()
    sheets = {"blind": [], "key": [], "metrics": []}
    markdown = ["# 回复盲评", "", "同题内比较，编号不跨题对应。", ""]
    for number, group in enumerate(groups.values(), 1):
        rng.shuffle(group)
        question = f"Q{number:03}"
        kind = group[0][0].kind
        topic = "日报" if kind == "daily" else "图注接话"
        markdown.extend([f"## {question} · {topic}", ""])
        for index, (case, model, text) in enumerate(group, 1):
            tag = {"case": question, "label": f"R{index:02}"}
            blind = model_names.sub("[模型]", PRIVATE.sub("[已隐藏]", text))
            sheets["blind"].append(dict(tag, kind=kind, text=blind))
            sheets["key"].append(
                dict(tag, id=case.id, variant=case.variant, model=model)
            )
            sheets["metrics"].append(dict(tag, **metrics(case, text)))
            # Indented code keeps even Markdown images and fences in replies inert.
            markdown.extend(
                [
                    f"### {tag['label']}",
                    "",
                    *("    " + line for line in blind.splitlines()),
                    "",
                ]
            )
    for name, records in sheets.items():
        with (folder / f"{name}.jsonl").open(
            "x", encoding="utf-8", newline="\n"
        ) as output:
            for record in records:
                print(json.dumps(record, ensure_ascii=False), file=output)
    with (folder / "blind.md").open("x", encoding="utf-8", newline="\n") as output:
        output.write("\n".join(markdown))


def live_settings(args, cases, count):
    if not (
        args.models and args.endpoint and args.key_env and args.max_calls is not None
    ):
        raise Problem("执行需要 --models、--endpoint、--key-env 和 --max-calls。")
    if not count <= args.max_calls <= MAX_CALLS:
        raise Problem(
            f"须一次覆盖整个矩阵，计划 {count} 次，--max-calls 最大 {MAX_CALLS}。"
        )
    try:
        target = urlsplit(args.endpoint)
        if (
            target.scheme != "https"
            or not target.hostname
            or target.port == 0
            or target.username is not None
            or not target.path.endswith("/chat/completions")
            or any(c in args.endpoint for c in "?#\\")
            or not re.fullmatch(r"[!-~]+", args.endpoint)
        ):
            raise ValueError
    except ValueError:
        raise Problem(
            "请明确指定完整 HTTPS chat/completions 地址，不能含凭据、查询或片段。"
        ) from None
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.key_env):
        raise Problem("--key-env 只接收环境变量名。")
    key = os.getenv(args.key_env, "")
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{1,4096}", key) or key in args.endpoint:
        raise Problem("指定的环境变量缺失或凭据格式无效。")
    if any(key in value for case in cases.values() for value in case) or any(
        key in m for m in args.models
    ):
        raise Problem("输入含有凭据，请先脱敏。")
    return target, key


def complete(target, key, model, case):
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": case.system},
            {"role": "user", "content": case.prompt},
        ],
        "max_tokens": 2048,
        "stream": False,
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    # A single POST, without redirect handling or SDK retries.
    with closing(
        HTTPSConnection(target.hostname, target.port, timeout=45)
    ) as connection:
        connection.request("POST", target.path, json.dumps(payload).encode(), headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError
        raw = response.read(MAX_RESPONSE + 1)
    if len(raw) > MAX_RESPONSE:
        raise ValueError
    text = json.loads(raw)["choices"][0]["message"]["content"]
    if (
        not isinstance(text, str)
        or len(text) > MAX_TEXT
        or key in text
        or target.hostname in text.lower()
    ):
        raise ValueError
    text.encode("utf-8")
    return text


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally includes the offending value in stderr.
        super().error("参数有误，请用 --help 查看用法。")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--cases", required=True, type=Path, help="本机冻结题目 JSONL")
    parser.add_argument(
        "--models", nargs="+", help="空格分隔的模型名，导入时可用于核对"
    )
    parser.add_argument("--out", type=Path, help="新的本机输出目录，不能已存在")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--results", type=Path, help="只导入本机答卷 JSONL")
    mode.add_argument(
        "--dry-run", action="store_true", help="仅列计划，不读密钥，不写文件（默认）"
    )
    mode.add_argument(
        "--execute",
        action="store_true",
        help="向指定提供商发送输入，可能产生费用，失败不重试",
    )
    parser.add_argument("--endpoint", help="完整 HTTPS chat/completions 地址")
    parser.add_argument("--key-env", help="存放密钥的环境变量名")
    parser.add_argument(
        "--max-calls", type=int, help=f"执行时必填，总调用上限 1 到 {MAX_CALLS}"
    )
    args = parser.parse_args(argv)
    try:
        cases = load_cases(args.cases)
        models = args.models or []
        check_models(models)
        count = len(cases) * len(models)
        if not (args.results or args.execute):
            print(
                f"预演：每个模型 {len(cases)} 条，指定 {len(models)} 个模型，计划 {count} 次，实际调用 0 次。"
            )
            print("执行会发送完整提示，提供商可能按输入、输出及推理用量收费。")
            return 0
        if not args.out:
            raise Problem("请用 --out 指定一个新目录。")
        if args.results:
            if any(
                x is not None for x in (args.endpoint, args.key_env, args.max_calls)
            ):
                raise Problem("离线导入不接收调用参数。")
            replies, models = load_results(args.results, cases, models)
        else:
            target, key = live_settings(args, cases, count)
        local_path(args.out).mkdir(mode=0o700)
        if args.execute:
            print(
                f"即将向提供商发送完整提示，计划 {count} 次，可能收费，失败不重试。",
                flush=True,
            )
            replies = {}
            for pair, case in cases.items():
                for model in models:
                    try:
                        replies[(*pair, model)] = complete(target, key, model, case)
                    except Exception:  # noqa: BLE001 - never print a provider exception, URL or body
                        raise Problem(
                            f"第 {len(replies) + 1} 次请求或响应无效，已停止，已发请求可能计费。"
                        ) from None
        publish(args.out, cases, replies, models)
        print(
            f"已生成 {len(replies)} 份答卷，实际调用 {count if args.execute else 0} 次。请单独保管答案。"
        )
        return 0
    except Problem as error:
        print(error, file=sys.stderr)
    except (OSError, ValueError):
        print(
            "本机读写失败，请核对 UTF-8、路径、权限和输出目录是否已存在。",
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
