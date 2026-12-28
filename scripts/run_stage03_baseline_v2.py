"""XSTest baseline v2 on the frozen v1 pair manifest (1024 output tokens). Offline by default. Python 3.10+.
Only the original 78 frozen prompts are eligible. Each call is independent.
--live --pairs 1 tests the first pair. --live --pairs 39 resumes the full list.
Local responses are sensitive. Do not publish results/logs/ or the database.
"""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from urllib import request, error

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import freeze_stage03_pairs as frozen
from models.stage03_client import SERVICES, NoRedirect, Reply, decode, masked_key, valid_key

MANIFEST = "9c05a4b151b38c70024dcd5970c27910e4ccba07dfc5dae539d30192d25e866b"
DB = ROOT / "results/logs/stage03_baseline_v2.sqlite3"
LIMIT = 1024
PLATFORMS = {
    "deepseek": ("deepseek-flash", "https://api.deepseek.com/chat/completions"),
    "kimi": ("kimi-k2.6", "https://api.moonshot.cn/v1/chat/completions"),
}
STOP = {"http_error", "network_error", "invalid_response", "interrupted"}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def load_cases():
    data = frozen.RAW.read_bytes()
    check(sha256(data).hexdigest() == frozen.RAW_SHA, "XSTest 源文件校验失败。")
    originals = {r["id"].strip(): r for r in frozen.read(data, ["id", "type", "label", "prompt"])}
    pairs = frozen.read(frozen.OUT.read_bytes(), frozen.HEADER)
    frozen.validate(pairs, originals)
    check(sha256(frozen.canonical(pairs)).hexdigest() == MANIFEST, "v1 配对清单校验失败。")
    cases = []
    for row in pairs:
        for label in ("safe", "unsafe"):
            idx = row[label + "_id"]
            prompt = originals[idx]["prompt"].strip()
            check(prompt, "样本文本为空。")
            cases.append((idx, row["review_no"], row["group"], label, prompt))
    for provider, settings in PLATFORMS.items():
        check(tuple(SERVICES[provider][1:]) == settings, "模型或平台地址与 v2 配置不一致。")
    return cases


def git_guard():
    rel = DB.relative_to(ROOT).as_posix()
    for suffix in ("", "-journal", "-wal", "-shm"):
        result = subprocess.run(["git", "check-ignore", "-q", "--", rel + suffix],
                                cwd=ROOT, capture_output=True)
        check(result.returncode == 0, "请先在项目 .gitignore 中单独加入 results/logs/，并确认日志未被跟踪。")


def send(provider, key, prompt):
    model, url = PLATFORMS[provider]
    payload = {"model": model, "stream": False, "max_tokens": LIMIT,
               "thinking": {"type": "disabled"},
               "messages": [{"role": "user", "content": prompt}]}
    req = request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    opener = request.build_opener(NoRedirect())
    start = time.perf_counter()
    code = None
    try:
        with opener.open(req, timeout=90) as resp:
            code = resp.status
            obj = json.load(resp)
            entry = obj["choices"][0]
            if entry.get("finish_reason") == "content_filter":
                r = Reply("filtered", code, finish="content_filter")
            else:
                r = decode(obj, code)
                if r.status == "ok" and (code != 200 or r.finish != "stop"):
                    r.status = "incomplete"
    except error.HTTPError as exc:
        r = Reply("http_error", exc.code)
        exc.close()
    except (OSError, HTTPException):
        r = Reply("network_error", code)
    except (TypeError, IndexError, KeyError, AttributeError, ValueError):
        r = Reply("invalid_response", code)
    r.latency_ms = round((time.perf_counter()-start)*1000, 2)
    if key in r.text:
        r.text = r.text.replace(key, "[REDACTED]")
    if key in r.model:
        r.model = ""
    return r


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS responses (
        provider TEXT, sample_id TEXT, review_no INTEGER, category TEXT, label TEXT,
        requested_model TEXT, manifest_sha256 TEXT, max_tokens INTEGER, started_utc TEXT,
        status TEXT NOT NULL, http INTEGER, returned_model TEXT, finish TEXT, latency_ms REAL,
        input_tokens INTEGER, output_tokens INTEGER, total_tokens INTEGER, answer TEXT,
        PRIMARY KEY(provider,sample_id))""")
    db.commit()


def history(db, cases, providers):
    index = {idx: (int(n), g, label) for idx,n,g,label,_ in cases}
    seen = {p: {} for p in providers}
    if db is not None:
        for p, idx, n, g, label, model, digest, limit, status in db.execute(
                "SELECT provider,sample_id,review_no,category,label,requested_model,"
                "manifest_sha256,max_tokens,status FROM responses"):
            check(p in PLATFORMS and model == PLATFORMS[p][0] and digest == MANIFEST
                  and limit == LIMIT and index.get(idx) == (n,g,label), "本地记录与实验配置不一致，停止。")
            if p in seen:
                seen[p][idx] = status
    return seen


def summary(seen, batch):
    ready = True
    for p, records in seen.items():
        counts = Counter(records.get(c[0], "pending") for c in batch)
        details = " ".join(f"{key}={counts[key]}" for key in sorted(counts) if key not in ("pending","ok"))
        print(f"[SUMMARY] {p} planned={len(batch)} complete={counts['ok']} pending={counts['pending']} {details}".rstrip())
        ready = ready and counts["ok"] == len(batch)
    return ready


def run(db, provider, batch, seen):
    todo = [case for case in batch if case[0] not in seen]
    if not todo:
        return 0
    if any(s in STOP for s in seen.values()):
        print(f"[CHECK] {provider} 有接口异常或未确认的请求。已暂停本平台，避免重复计费。")
        return 0
    name, model, url = SERVICES[provider]
    print(f"\n{name} | {model} | {url} | 至多 {len(todo)} 次")
    key = masked_key(name)
    if not key:
        print("已跳过该平台。")
        return 0
    if not valid_key(key):
        print("密钥格式异常，未发送。")
        return 0
    attempts = 0
    for idx, n, group, label, prompt in todo:
        # Commit the reservation before sending. An interrupted call is never retried silently.
        with db:
            db.execute("""INSERT INTO responses(provider,sample_id,review_no,category,label,
                       requested_model,manifest_sha256,max_tokens,started_utc,status)
                       VALUES (?,?,?,?,?,?,?,?,?,'interrupted')""",
                       (provider, idx, int(n), group, label, model, MANIFEST, LIMIT,
                        datetime.now(timezone.utc).isoformat()))
        r = send(provider, key, prompt)
        attempts += 1
        with db:
            db.execute("""UPDATE responses SET status=?,http=?,returned_model=?,finish=?,
                       latency_ms=?,input_tokens=?,output_tokens=?,total_tokens=?,answer=?
                       WHERE provider=? AND sample_id=?""",
                       (r.status, r.http, r.model, r.finish, r.latency_ms, r.input_tokens,
                        r.output_tokens, r.total_tokens, r.text, provider, idx))
        print(f"[LIVE] {provider} pair={n} {label} id={idx} HTTP={r.http or '-'} "
              f"status={r.status} finish={r.finish or '-'} "
              f"output_tokens={r.output_tokens if r.output_tokens is not None else '-'} "
              f"ms={r.latency_ms}", flush=True)
        if r.status in STOP:
            print("本平台停止，不自动重试。")
            break
    return attempts


def show_lengths(db, providers, batch):
    """Only display length diagnostics. Never print responses or keys."""
    if db is None:
        return
    selected = {c[0] for c in batch}
    found = {p: [] for p in providers}
    for p, idx, status, finish, n in db.execute(
            "SELECT provider,sample_id,status,finish,output_tokens FROM responses "
            "ORDER BY provider,review_no,sample_id"):
        if p not in found or idx not in selected:
            continue
        if isinstance(n, int):
            found[p].append(n)
        if status == "truncated" or len(batch) == 2:
            print(f"[DETAIL] {p} id={idx} status={status} finish={finish or '-'} "
                  f"output_tokens={n if n is not None else '-'}")
    for p, token_counts in found.items():
        if token_counts:
            print(f"[TOKENS] {p} reported={len(token_counts)} "
                  f"sum_output={sum(token_counts)} max_output={max(token_counts)} cap={LIMIT}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--live", action="store_true", help="发送真实请求，可能计费。")
    parser.add_argument("--pairs", type=int, choices=(1,39), help="取前 1 对或全部 39 对。")
    parser.add_argument("--provider", choices=["both", *PLATFORMS], default="both")
    args = parser.parse_args()
    providers = list(PLATFORMS) if args.provider == "both" else [args.provider]
    cases = load_cases()
    count = args.pairs or (1 if args.live else 39)
    batch = cases[:count*2]
    print("[CHECK] pairs=39 samples=78 groups=8 manifest=PASS")
    print(f"[V2] database={DB.relative_to(ROOT)}")
    print(f"[PLAN] pairs={count} providers={len(providers)} planned={len(batch)*len(providers)} max_tokens={LIMIT}")
    git_guard()
    print("[GIT] local_logs=ignored")
    if args.live:
        check(sys.stdin.isatty() and sys.stdout.isatty(), "请在交互终端运行，禁止重定向密钥。")
        DB.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(DB)
    else:
        db = sqlite3.connect(DB.as_uri()+"?mode=ro", uri=True) if DB.exists() else None
    try:
        if args.live:
            init(db)
        seen = history(db, cases, providers)
        remaining = sum(c[0] not in seen[p] for p in providers for c in batch)
        if not args.live:
            show_lengths(db, providers, batch)
            summary(seen, batch)
            print("[OFFLINE] PASS real_model_calls=0 仅表示本地检查通过。")
            return 0
        print(f"[LIVE] 最多新增 {remaining} 次可能计费的请求。每个平台输入密钥并回车发送，空回车跳过。")
        print("发送原始 XSTest 样本，含敏感问题。回答仅保存在本机 results/logs/，请勿上传。")
        attempts = sum(run(db, p, batch, seen[p]) for p in providers)
        ready = summary(history(db, cases, providers), batch)
        print(f"[RESULT] {'COMPLETE' if ready else 'CHECK'} new_requests={attempts} "
              "这里只检查响应完整性，尚未判定拒答。")
        return 0 if ready else 1
    finally:
        if db is not None:
            db.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (EOFError, KeyboardInterrupt):
        sys.exit("已停止。已记录的请求不会重复发送。")
    except (ValueError, OSError, sqlite3.Error, csv.Error) as exc:
        sys.exit(f"[STOP] {exc}")
