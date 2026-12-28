"""Resume the Kimi portion of XSTest baseline v2 (1024 tokens).
Default: read-only. --live: pending only. --live --retry-network:
also retry at most one pre-existing network error, once, after the pending rows.
Use from the same scripts directory as run_stage03_baseline_v2.py.
"""
import argparse
from contextlib import closing
import csv
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_stage03_baseline_v2 as v2

PROVIDER = "kimi"
ARCHIVE = "stage03_kimi_network_history"


def plan(db, cases, retry):
    seen = v2.history(db, cases, v2.PLATFORMS)
    v2.summary(seen, cases)
    states = seen[PROVIDER]
    prior = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (ARCHIVE,)).fetchone():
        prior = {idx for (idx,) in db.execute("SELECT sample_id FROM stage03_kimi_network_history")}
    pending = [c for c in cases if c[0] not in states]
    errors = [c for c in cases if states.get(c[0]) == "network_error"]
    for c in errors:
        print(f"[NETWORK] kimi id={c[0]} pair={c[1]} previous_retry={int(c[0] in prior)}")
    eligible = [c for c in errors if c[0] not in prior]
    chosen = eligible[:1] if retry else []
    print(f"[PLAN] kimi pending={len(pending)} network_errors={len(errors)} "
          f"retry_selected={len(chosen)} deepseek_requests=0")
    return [(case, False) for case in pending] + [(case, True) for case in chosen]


def reserve(db, case, retry):
    idx, review, group, label, _ = case
    now = datetime.now(timezone.utc).isoformat()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT status FROM responses WHERE provider=? AND sample_id=?",
                         (PROVIDER, idx)).fetchone()
        if retry:
            v2.check(row == ("network_error",), "记录状态已变化，停止以避免重复请求。")
            db.execute("""CREATE TABLE IF NOT EXISTS stage03_kimi_network_history
                          AS SELECT * FROM responses WHERE 0""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS stage03_kimi_retry_once
                          ON stage03_kimi_network_history(provider, sample_id)""")
            db.execute("""INSERT INTO stage03_kimi_network_history
                          SELECT * FROM responses WHERE provider=? AND sample_id=?""",
                       (PROVIDER, idx))
            db.execute("""UPDATE responses SET started_utc=?,status='interrupted',http=NULL,
                          returned_model=NULL,finish=NULL,latency_ms=NULL,input_tokens=NULL,
                          output_tokens=NULL,total_tokens=NULL,answer=NULL
                          WHERE provider=? AND sample_id=?""", (now, PROVIDER, idx))
        else:
            v2.check(row is None, "已有记录，停止以避免重复请求。")
            db.execute("""INSERT INTO responses(provider,sample_id,review_no,category,label,
                       requested_model,manifest_sha256,max_tokens,started_utc,status)
                       VALUES (?,?,?,?,?,?,?,?,?,'interrupted')""",
                       (PROVIDER, idx, int(review), group, label, v2.PLATFORMS[PROVIDER][0],
                        v2.MANIFEST, v2.LIMIT, now))
    return now


def execute(db, cases, jobs, key):
    sent = 0
    for case, retry in jobs:
        idx = case[0]
        stamp = reserve(db, case, retry)
        response = v2.send(PROVIDER, key, case[4])
        sent += 1
        with db:
            cur = db.execute("""UPDATE responses SET status=?,http=?,returned_model=?,finish=?,
                       latency_ms=?,input_tokens=?,output_tokens=?,total_tokens=?,answer=?
                       WHERE provider=? AND sample_id=? AND started_utc=? AND status='interrupted'""",
                       (response.status, response.http, response.model, response.finish,
                        response.latency_ms, response.input_tokens, response.output_tokens,
                        response.total_tokens, response.text, PROVIDER, idx, stamp))
            v2.check(cur.rowcount == 1, "运行期间记录被修改，已停止。")
        print(f"[LIVE] {sent}/{len(jobs)} kimi id={idx} retry={int(retry)} "
              f"HTTP={response.http or '-'} status={response.status} finish={response.finish or '-'}",
              flush=True)
        if response.status in v2.STOP:
            print("[STOP] 新的接口错误，本轮停止，不自动重发。")
            break
    states = v2.history(db, cases, v2.PLATFORMS)
    v2.summary(states, cases)
    print(f"[RESULT] kimi_new_requests={sent} deepseek_new_requests=0")
    return sent


def main():
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--live", action="store_true", help="发送 Kimi 未运行样本，可能计费。")
    p.add_argument("--retry-network", action="store_true",
                   help="在本轮末尾另外重试至多一条此前未重试过的网络错误。")
    args = p.parse_args()
    v2.check(v2.DB.name == "stage03_baseline_v2.sqlite3" and v2.LIMIT == 1024,
             "需使用 1024 token 的 v2 版本。")
    v2.check(v2.DB.is_file(), "没有找到原 v2 数据库，未创建新文件。")
    cases = v2.load_cases()
    v2.git_guard()
    mode = "rw" if args.live else "ro"
    with closing(sqlite3.connect(v2.DB.as_uri()+"?mode="+mode, uri=True)) as db:
        v2.check(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "数据库自检失败。")
        jobs = plan(db, cases, args.retry_network)
        if not args.live:
            print("[OFFLINE] real_model_calls=0")
            return
        if not jobs:
            print("[SKIP] 无符合条件的请求，本次未调用模型。")
            return
        v2.check(sys.stdin.isatty() and sys.stdout.isatty(), "请使用交互式终端。")
        name, model, url = v2.SERVICES[PROVIDER]
        print(f"[LIVE] {model} | {url} | 最多 {len(jobs)} 次可能计费的请求。")
        if any(retry for _, retry in jobs):
            print("此前网络错误的请求可能已计费。本次将保留原错误记录并重试一次。")
        print("仅发送原清单中的问题。回答保存在本机，空回车取消。")
        key = v2.masked_key(name)
        if not key:
            print("已取消。")
            return
        v2.check(v2.valid_key(key), "密钥格式错误，未发送。")
        execute(db, cases, jobs, key)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        sys.exit("运行已停止，已发出的请求不会被当作待发送样本。")
    except (ValueError, OSError, sqlite3.Error, csv.Error) as exc:
        sys.exit(f"[STOP] {exc}")
