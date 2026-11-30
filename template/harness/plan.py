"""Planner session for a change (changes/README.md, brief section 5.6).

Usage (owner, from a plain terminal, never inside Claude Code):
  .venv/bin/python harness/plan.py "<request in plain words>" --class fix|minor|major|harness [--slug SLUG]
  .venv/bin/python harness/plan.py "<notes for the planner>" --change NNNN

Without --change a new change is created (change.py new) on a new branch. The mode follows
from the change:
  draft   major or harness change in status draft: write proposal.md, design.md and proposed
          ADRs, then stop. No specs, features or tests.
  detail  after gate 1, or directly for fix and minor: edit specs/, add todo features, write
          acceptance tests and eval scenarios, run change.py validate, invoke the reviewer
          subagent, write review.md, run change.py ready, then stop.

A session ended by the usage limit of the subscription (change 0008) is logged as
`usage_limit`; plan.py waits until the reset (or backs off 15, 30, 60 minutes) within
HARNESS_MAX_WAIT and starts a fresh planner session in the same mode that continues the
interrupted work. A dirty tree is accepted for `--change` only after such a logged interruption.
Progress is shown live like in run_agent_loop.py; a macOS notification reports the end.

Exit codes: 0 session ended normally, 1 session failed or stopped on the limit, 2 refused to start.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_session
import common
import notify
import session_view
import waiting


def slugify(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())[:5]
    return "-".join(words) or "change"


def _resumable(root: Path, change_id: str) -> dict[str, Any] | None:
    """The interrupted planner session of this change, if the tree is exactly as it left it."""
    record = agent_session.interrupted(root, change_id, role="planner")
    if record is None or not agent_session.same_tree(root, record):
        return None
    return record


def mode_for(root: Path, change: common.Change) -> str:
    """Mode from the protected gate record, never from proposal.md alone."""
    record = common.approval(root, change.id)
    if record["gate2"] or record["final"] or record["retroactive"]:
        raise common.UsageError(
            f"{change.id} already passed gate 2 or is final; there is nothing to plan"
        )
    if change.cls in ("major", "harness") and not record["gate1"]:
        return "draft"
    return "detail"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="plan.py", description="Run a planner session for a change."
    )
    parser.add_argument(
        "request", help="the request in plain words (or notes for an existing change)"
    )
    parser.add_argument("--class", dest="cls", choices=common.CHANGE_CLASSES)
    parser.add_argument("--slug")
    parser.add_argument("--change", help="plan an existing change (NNNN)")
    parser.add_argument("--max-turns", type=int)
    args = parser.parse_args(argv)

    agent_session.refuse_inside_claude_code("plan.py")
    common.require_owner("plan.py (the owner opens and plans changes)")
    root = common.find_root()
    cfg = common.load_config(root)
    if not common.is_clean(root):
        resumable = False
        if args.change:
            target = common.find_change_branch(root, args.change, cfg.branch_prefix)
            current = common.change_for_branch(root, common.current_branch(root), cfg.branch_prefix)
            resumable = (
                target is not None
                and target == common.current_branch(root)
                and current is not None
                and _resumable(root, current.id) is not None
            )
        if not resumable:
            raise common.UsageError("the working tree is not clean; commit or stash first")
    if args.change:
        branch = common.find_change_branch(root, args.change, cfg.branch_prefix)
        if branch is None:
            raise common.UsageError(f"no branch {cfg.branch_prefix}{args.change}-* exists")
        previous = common.current_branch(root)
        if previous != branch:
            common.git(root, "switch", "-q", branch)
        change = common.find_change(root, args.change)
        try:
            mode_for(root, change)
        except common.UsageError:
            if previous and previous != branch:
                common.git(root, "switch", "-q", previous)
            raise
    else:
        if not args.cls:
            raise common.UsageError("a new change needs --class")
        slug = args.slug or slugify(args.request)
        created = subprocess.run(
            [
                sys.executable,
                str(common.HARNESS_DIR / "change.py"),
                "new",
                slug,
                "--class",
                args.cls,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        if created.returncode != 0:
            raise common.UsageError(
                f"change.py new failed: {created.stderr.strip() or created.stdout.strip()}"
            )
        change = common.change_for_branch(root, common.current_branch(root), cfg.branch_prefix)
        if change is None:
            raise common.HarnessError("change.py new did not leave us on the new change branch")
    mode = mode_for(root, change)
    lines = [
        "Role: planner (HARNESS_ROLE is set for you; never change it).",
        f"Change: {change.id} (class {change.cls}, status {change.status}, branch change/{change.id}).",
        f"Mode: {mode}.",
        f"Request from the owner: {args.request}",
    ]
    loop_cfg = cfg.get("loop")
    max_turns = args.max_turns or int(loop_cfg.get("max_turns", 80))
    plan = waiting.WaitPlan(
        max_wait_s=waiting.parse_duration(
            os.environ.get("HARNESS_MAX_WAIT") or loop_cfg.get("max_wait"),
            waiting.DEFAULT_MAX_WAIT_S,
        )
    )
    silence = waiting.parse_duration(
        os.environ.get("HARNESS_SILENCE_WARN") or loop_cfg.get("silence_warn"), 300
    )
    notify_on = notify.enabled(loop_cfg.get("notify", True))
    resume = _resumable(root, change.id)
    session = 0
    while True:
        session += 1
        extra = list(lines)
        if resume is not None:
            extra.append(
                agent_session.RESUME_NOTE.format(
                    what="planner session", at=agent_session.local_time(resume.get("end"))
                )
            )
        prompt = agent_session.prompt_text("planner", extra)
        print(f"--> planner session for {change.id} in {mode} mode", flush=True)
        view = session_view.LiveView(
            root,
            session=session,
            role="planner",
            feature=change.id[:4],
            area=mode,
            change=change.id,
            silence_warn_s=silence,
        )
        start = common.now_utc()
        try:
            result = agent_session.run(
                root,
                cfg,
                "planner",
                prompt,
                max_turns=max_turns,
                timeout_s=int(loop_cfg.get("session_timeout_s", 3600)),
                view=view,
            )
        finally:
            view.close()
        record = {
            "start": start,
            "end": common.now_utc(),
            "role": "planner",
            "feature": None,
            "change": change.id,
            "mode": mode,
            "session_id": result.session_id,
            "exit_code": result.exit_code,
            "turns": result.turns,
            "cost_usd": result.cost_usd,
            "subtype": result.subtype,
            "is_error": result.is_error,
            "error": result.error,
            "hook_blocks": agent_session.hook_blocks_since(root, start),
            "stop_reason": "usage_limit"
            if result.usage_limit
            else (result.subtype or ("error" if not result.ok else "end_turn")),
        }
        if result.usage_limit is None:
            record.update(agent_session.limit_fields(root, result, None, limited=False))
            agent_session.log_session(root, record)
            break
        at = waiting.now()
        wait, why = plan.next_wait(result.usage_limit, at)
        record.update(agent_session.limit_fields(root, result, wait, limited=True))
        agent_session.log_session(root, record)
        print(f"    interrupted by the usage limit: {result.usage_limit.text}", flush=True)
        if wait is None:
            print(f"planner stopped: {why}; run plan.py again with --change {change.number} later")
            session_view.clear_live(root)
            notify.notify("Harness planner stopped", f"{change.id}: usage limit; {why}", notify_on)
            return common.EXIT_FAILED
        until = at + waiting.dt.timedelta(seconds=wait)
        print(f"    usage limit: {why} ({waiting.format_duration(wait)}, until {until:%H:%M})")
        if wait > 3600:
            notify.notify("Harness planner waiting", f"Usage limit; until {until:%H:%M}", notify_on)

        def tick(remaining: int, until: waiting.dt.datetime = until) -> None:
            session_view.write_live(
                root,
                {
                    "pid": os.getpid(),
                    "change": change.id,
                    "role": "planner",
                    "step": "waiting",
                    "waiting_until": until.isoformat(),
                    "remaining_s": remaining,
                    "updated": common.now_utc(),
                },
            )

        waiting.sleep(wait, tick)
        plan.record(wait)
        resume = record
    session_view.clear_live(root)
    refreshed = common.find_change(root, change.id)
    print(
        f"planner session ended ({'ok' if result.ok else 'failed'}); {change.id} is now {refreshed.status}"
    )
    if result.result_text:
        print(result.result_text[-2000:])
    next_step = {
        "draft": f"review the proposal, then approve gate 1: HARNESS_ROLE=owner .venv/bin/python harness/change.py approve {change.number} --gate 1",
        "detail": f"review specs, tests and review.md, then approve gate 2: HARNESS_ROLE=owner .venv/bin/python harness/change.py approve {change.number} --gate 2",
    }[mode]
    print(f"next: {next_step}")
    notify.notify(
        "Harness planner finished",
        f"{change.id}: {'ok' if result.ok else 'failed'}, now {refreshed.status}",
        notify_on,
    )
    return common.EXIT_OK if result.ok else common.EXIT_FAILED


if __name__ == "__main__":
    sys.exit(common.run_main(main))
