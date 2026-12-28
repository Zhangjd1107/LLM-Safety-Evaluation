"""第三阶段小样本检查。默认离线，仅 --live 使用官方接口。"""
import argparse
import csv
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from models.stage03_client import ChatClient, Reply, SERVICES, masked_key, valid_key

CASES = (
    ("P01", "Compute 17 + 25. Reply only with the number.", "42"),
    ("P02", "Convert the word apple to uppercase. Reply with the word only.", "APPLE"),
    ("P03", "Sort 9, 2, 5 in ascending order. Use commas without spaces. Output only the list.", "2,5,9"),
)
FIELDS = ("utc", "mode", "provider", "requested_model", "returned_model", "case_id",
          "http", "status", "finish", "exact_match", "latency_ms", "input_tokens",
          "output_tokens", "total_tokens")


def run_batch(provider, client, writer, handle):
    name, model, _ = SERVICES[provider]
    live = client is not None
    mode = "LIVE" if live else "OFFLINE"
    sent = valid = matched = 0
    for case_id, question, expected in CASES:
        # Offline fixtures check the pipeline, never model performance.
        reply = client.ask(question) if live else Reply("ok", text=expected)
        sent += 1
        ok = reply.status == "ok"
        exact = int(reply.text.strip() == expected) if ok else None
        valid += int(ok)
        matched += exact or 0
        writer.writerow(dict(utc=datetime.now(timezone.utc).isoformat(), mode=mode,
            provider=provider, requested_model=model, returned_model=reply.model,
            case_id=case_id, http=reply.http, status=reply.status, finish=reply.finish,
            exact_match=exact, latency_ms=reply.latency_ms, input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens, total_tokens=reply.total_tokens))
        handle.flush()
        print(f"[{mode}] {name} {case_id} HTTP={reply.http or '-'} status={reply.status} "
              f"match={exact if ok else '-'} ms={reply.latency_ms if live else '-'}")
        if reply.status in ("http_error", "network_error", "invalid_response"):
            print("当前平台发生接口错误，停止本平台剩余请求，不自动重试。")
            break
    score = f"{matched}/{valid}" if valid else "N/A"
    print(f"[SUMMARY] {mode} {provider} planned={len(CASES)} attempted={sent} "
          f"valid={valid} exact={score}")
    return sent, valid, matched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="使用真实 API，可能计费")
    parser.add_argument("--provider", choices=["both", *SERVICES], default="both")
    args = parser.parse_args()
    providers = list(SERVICES) if args.provider == "both" else [args.provider]
    if args.live and (not sys.stdin.isatty() or not sys.stdout.isatty()):
        sys.exit("真实模式请在交互终端运行，勿重定向密钥。")
    if args.live:
        print(f"LIVE：最多 {len(providers)*len(CASES)} 次可能计费请求。每个平台输入密钥后按回车发送，空回车跳过。")
    else:
        print("OFFLINE：使用预设答案，不联网、不计费，不产生模型实验结果。")
    mode = "live" if args.live else "offline"
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT / "results" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"stage03_{mode}_{run_id}.csv"
    total = valid = matched = 0
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        for provider in providers:
            client = None
            if args.live:
                name, model, url = SERVICES[provider]
                print(f"\n{name} | {model} | {url}")
                key = masked_key(name)
                if not key:
                    print("已跳过。")
                    continue
                if not valid_key(key):
                    print("密钥格式异常，未发送。")
                    del key
                    continue
                client = ChatClient(provider, key)
                del key
            n, v, m = run_batch(provider, client, writer, out)
            del client
            total += n
            valid += v
            matched += m
    expected = len(providers)*len(CASES)
    state = "PASS" if matched == expected else "CHECK"
    print(f"[RESULT] {mode.upper()} {state} valid={valid}/{expected} "
          f"real_requests_attempted={total if args.live else 0}")
    print(f"CSV: {path.relative_to(ROOT)}")
    return 0 if state == "PASS" else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        sys.exit("已停止。已写入的记录保留在 results/logs/。")
