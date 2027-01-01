#!/usr/bin/env python3
"""Record a published data build in the repo, so every OpenAlex refresh lands on main through a pull request.

  record   write data-updates/latest.json (what this build contains and how it differs from the last one),
           add a line to data-updates/CHANGELOG.md and write the pull request's body to --body-out

The data itself stays on Hugging Face (scripts/hf_sync.py); these small files are the reviewable record.
With --staged the build went to the Hugging Face "staging" branch: merging the PR promotes it to the site
(.github/workflows/promote-data.yml).
"""

import argparse
import json
import os
import sys

# Standard library only.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "public", "data")
PREVIOUS_DIR = os.path.join(ROOT, ".cache", "previous")
UPDATES_DIR = os.path.join(ROOT, "data-updates")
TOP_CHANGES = 10


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def university_names(data_dir):
    rows = read_json(os.path.join(data_dir, "universities.json"), []) or []
    return {u.get("id"): u.get("name") or u.get("id") for u in rows if isinstance(u, dict)}


def summarize(data_dir, previous_dir, mode, run_url, staged, date):
    status = read_json(os.path.join(data_dir, "pipeline_status.json"), {}) or {}
    previous = read_json(os.path.join(previous_dir, "pipeline_status.json"), {}) or {}
    meta = read_json(os.path.join(data_dir, "metadata.json"), {}) or {}
    now = status.get("per_institution") or {}
    before = previous.get("per_institution") or {}
    names = university_names(data_dir)
    changes = []
    for uid in sorted(set(now) | set(before)):
        delta = int(now.get(uid) or 0) - int(before.get(uid) or 0)
        if delta:
            changes.append({"id": uid, "name": names.get(uid, uid), "before": int(before.get(uid) or 0),
                            "after": int(now.get(uid) or 0), "change": delta})
    changes.sort(key=lambda c: (-abs(c["change"]), c["name"] or ""))
    people = status.get("people")
    prev_people = previous.get("people")
    return {
        "date": date,
        "mode": mode,
        "staged": bool(staged),
        "people": people,
        "previous_people": prev_people,
        "change": (people - prev_people) if isinstance(people, int) and isinstance(prev_people, int) else None,
        "universities": status.get("universities"),
        "universities_changed": len(changes),
        "size_mb": status.get("size_mb"),
        "last_cdc_run": status.get("last_cdc_run") or meta.get("last_cdc_run"),
        "generated_at": status.get("generated_at") or meta.get("generated_at"),
        "warnings": status.get("warnings") or [],
        "run_url": run_url,
        "largest_changes": changes[:TOP_CHANGES],
    }


def signed(n):
    return f"{n:+,}" if isinstance(n, int) else "n/a"


def changelog_line(s):
    return (f"- {s['date']}: {s['mode']} update, {s['people']:,} researchers ({signed(s['change'])}), "
            f"{s['universities_changed']} universities changed"
            + (f" ([run]({s['run_url']}))" if s.get("run_url") else "") + "\n") if isinstance(s.get("people"), int) \
        else f"- {s['date']}: {s['mode']} update\n"


def pr_body(s, quality_report=""):
    lines = [f"Data {s['mode']} update from OpenAlex, {s['date']}.", ""]
    if isinstance(s.get("people"), int):
        lines.append(f"- **{s['people']:,} researchers** ({signed(s['change'])} since the last build) "
                     f"across {s.get('universities') or '?'} universities, {s.get('size_mb')} MB")
    lines.append(f"- {s['universities_changed']} universities changed")
    if s.get("last_cdc_run"):
        lines.append(f"- New works checked up to {s['last_cdc_run']}")
    if s.get("run_url"):
        lines.append(f"- Workflow run: {s['run_url']}")
    if s["largest_changes"]:
        lines += ["", "| University | Before | After | Change |", "|---|---:|---:|---:|"]
        lines += [f"| {c['name']} | {c['before']:,} | {c['after']:,} | {signed(c['change'])} |"
                  for c in s["largest_changes"]]
    if s["warnings"]:
        lines += ["", "Warnings:"] + [f"- {w}" for w in s["warnings"]]
    lines.append("")
    if s["staged"]:
        lines.append("The new data is on the Hugging Face `staging` branch. **Merging this PR publishes it to the "
                     "site**; closing it leaves the site on the current data. A newer update replaces this PR.")
    else:
        lines.append("The quality gate passed and the data is already live on Hugging Face; this PR records it "
                     "and merges itself.")
    if quality_report.strip():
        lines += ["", "<details><summary>Quality gate</summary>", "", quality_report.strip(), "", "</details>"]
    return "\n".join(lines) + "\n"


def record(data_dir, previous_dir, updates_dir, mode, run_url, staged, date, body_out, quality_report_path=None):
    s = summarize(data_dir, previous_dir, mode, run_url, staged, date)
    os.makedirs(updates_dir, exist_ok=True)
    with open(os.path.join(updates_dir, "latest.json"), "w", encoding="utf-8") as fh:
        json.dump(s, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    log_path = os.path.join(updates_dir, "CHANGELOG.md")
    existing = ""
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as fh:
            existing = fh.read()
    header = "# Data updates\n\nOne line per published OpenAlex build (newest first). Written by scripts/data_update_pr.py.\n\n"
    entries = existing[len(header):] if existing.startswith(header) else ""
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(header + changelog_line(s) + entries)
    report = ""
    if quality_report_path and os.path.exists(quality_report_path):
        with open(quality_report_path, encoding="utf-8") as fh:
            report = fh.read()
    if body_out:
        with open(body_out, "w", encoding="utf-8") as fh:
            fh.write(pr_body(s, report))
    return s


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["record"])
    p.add_argument("--data-dir", default=DATA_DIR)
    p.add_argument("--previous-dir", default=PREVIOUS_DIR)
    p.add_argument("--updates-dir", default=UPDATES_DIR)
    p.add_argument("--mode", default="cdc")
    p.add_argument("--date", required=True)
    p.add_argument("--run-url", default=None)
    p.add_argument("--staged", action="store_true")
    p.add_argument("--body-out", default=None)
    p.add_argument("--quality-report", default=os.path.join(ROOT, ".cache", "quality_gate_report.md"))
    args = p.parse_args(argv)
    s = record(args.data_dir, args.previous_dir, args.updates_dir, args.mode, args.run_url, args.staged,
               args.date, args.body_out, args.quality_report)
    print(f"Recorded {s['mode']} update: {s['people']} researchers, {s['universities_changed']} universities changed",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
