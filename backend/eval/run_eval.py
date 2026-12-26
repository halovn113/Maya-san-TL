#!/usr/bin/env python3
"""Translation Eval Harness — offline/online evaluation of translation pipeline.

Usage:
  python eval/run_eval.py --offline        # structural + pipeline correctness
  python eval/run_eval.py --online         # stub — prints SKIP for all cases
  python eval/run_eval.py --case <id>      # run 1 specific case (offline)
  python eval/run_eval.py --help
"""

import argparse
import asyncio
import datetime
import json
import logging
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Suppress noisy loggers during eval
logging.getLogger("novelflow").setLevel(logging.CRITICAL)


def _make_fake_ai_config():
    from dataclasses import dataclass, field

    @dataclass
    class RS:
        provider: str = "fake"
        model: str = "fake-model"
        base_url: str = ""
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 2048
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"
        enable_thinking: bool = False
        reasoning_effort: str = ""
        top_p: float = 1.0
        top_k: int = 0
        repeat_penalty: float = 1.0
        min_p: float = 0.0
        presence_penalty: float = 0.0
        frequency_penalty: float = 0.0
        seed: int = 0
        stop: list[str] = field(default_factory=list)
        n_ctx: int = 4096
        n_gpu_layers: int = 0
        n_threads: int = 4

    @dataclass
    class CS:
        mode: str = "separate"
        provider: str = "fake"
        model: str = "fake-model"
        base_url: str = ""
        api_key: str = ""
        temperature: float = 0.3
        max_tokens: int = 2048
        load_strategy: str = "auto"
        gguf_path: str = ""
        api_version: str = ""
        api_format: str = "openai"

        def get_role_config(self, role):
            return RS()

    return CS()


def _seed_project(project_root, case):
    """Create project directory structure and seed knowledge files."""
    for d in ("dictionary", "wiki", "summary", "style", "cache/translation", "lessons"):
        (project_root / "knowledge" / d).mkdir(parents=True, exist_ok=True)

    cfg = {
        "name": "eval",
        "source_lang": case.get("source_lang", "en"),
        "target_lang": case.get("target_lang", "vi"),
        "genre": case.get("genre", "western_fantasy"),
        "content_type": case.get("content_type", "novel"),
        "ai": {"mode": "shared", "provider": "fake"},
    }
    (project_root / "config.json").write_text(
        json.dumps(cfg, ensure_ascii=False), encoding="utf-8"
    )

    style = {
        "genre": case.get("genre", "western_fantasy"),
        "tone": "neutral",
        "source_language": case.get("source_lang", "en"),
    }
    (project_root / "knowledge" / "style" / "default.json").write_text(
        json.dumps(style, ensure_ascii=False), encoding="utf-8"
    )

    from knowledge.knowledge_compiler import KnowledgeCompiler

    compiler = KnowledgeCompiler(
        project_root,
        target_lang=case.get("target_lang", "vi"),
        content_type=case.get("content_type", "novel"),
    )
    for src, tgt in case.get("locked_terms", {}).items():
        compiler.dictionary.add_entry(source=src, target=tgt, category="name", locked=True)

    return compiler


def _count_expected_items(case):
    """Return total item count expected from this case."""
    if "chunks" in case:
        return sum(len(c["items"]) for c in case["chunks"])
    return len(case.get("items", []))


def _build_chunks(case):
    """Build chunk list — use `chunks` key if present, else derive from `items`."""
    if "chunks" in case:
        return case["chunks"]
    texts = [it["text"] for it in case["items"]]
    return [{"id": "A", "items": case["items"], "text": " ".join(texts)}]


def _run_checks(saved_chunks, case, provider):
    """Run all checks defined in case."""
    checks = case.get("checks", {})
    results: dict = {}

    # line_count_match
    if "line_count_match" in checks and checks["line_count_match"]:
        total_saved = sum(len(c.get("items", [])) for c in saved_chunks)
        total_exp = _count_expected_items(case)
        ok = total_saved == total_exp
        results["line_count_match"] = {
            "pass": ok,
            "message": "" if ok else f"expected {total_exp} items, got {total_saved}",
        }

    # no_placeholders
    if "no_placeholders" in checks and checks["no_placeholders"]:
        found = False
        for chunk in saved_chunks:
            for item in chunk.get("items", []):
                t = item.get("translation", "")
                if "\u27e6" in t or "\u27e7" in t:
                    found = True
                    break
            if found:
                break
        ok = not found
        results["no_placeholders"] = {
            "pass": ok,
            "message": "" if ok else "found placeholder tokens in translation",
        }

    # locked_terms
    if "locked_terms" in checks:
        missing: list[str] = []
        for term in checks["locked_terms"]:
            # check if term appears in source
            source_has = False
            if "chunks" in case:
                source_has = any(
                    term in it.get("text", "")
                    for ch in case["chunks"]
                    for it in ch.get("items", [])
                )
            else:
                source_has = any(
                    term in it.get("text", "") for it in case.get("items", [])
                )
            if not source_has:
                continue
            # look for term in translation
            found = False
            for chunk in saved_chunks:
                for item in chunk.get("items", []):
                    if term in item.get("translation", ""):
                        found = True
                        break
                if found:
                    break
            if not found:
                missing.append(term)
        ok = len(missing) == 0
        results["locked_terms"] = {
            "pass": ok,
            "message": "" if ok else f"terms not found in any translation: {missing}",
        }

    # has_quotes_in_items
    if "has_quotes_in_items" in checks:
        indices: list[int] = checks["has_quotes_in_items"]
        missing_quotes: list[int] = []
        for idx in indices:
            found_item = None
            for chunk in saved_chunks:
                for item in chunk.get("items", []):
                    if item.get("i") == idx:
                        found_item = item
                        break
                if found_item:
                    break
            if found_item is None:
                missing_quotes.append(idx)
            elif '"' not in found_item.get("translation", ""):
                missing_quotes.append(idx)
        ok = len(missing_quotes) == 0
        results["has_quotes_in_items"] = {
            "pass": ok,
            "message": "" if ok else f"items missing quotation marks: {missing_quotes}",
        }

    # translations_not_errors
    if "translations_not_errors" in checks and checks["translations_not_errors"]:
        error_items: list[str] = []
        for chunk in saved_chunks:
            for item in chunk.get("items", []):
                t = item.get("translation", "")
                if t.startswith("[ERROR:") or not t:
                    error_items.append(str(item.get("i", "?")))
        ok = len(error_items) == 0
        results["translations_not_errors"] = {
            "pass": ok,
            "message": "" if ok else f"items with error/empty translation: {error_items}",
        }

    # prev_lines_in_chunk_b
    if "prev_lines_in_chunk_b" in checks and checks["prev_lines_in_chunk_b"]:
        ok = False
        if len(provider.calls) >= 2:
            up = provider.calls[1].get("user_prompt", "")
            if "## Previous Translation" in up:
                ok = True
        results["prev_lines_in_chunk_b"] = {
            "pass": ok,
            "message": "" if ok else "## Previous Translation not found in chunk B's user prompt",
        }

    return results


async def run_case_offline(case):
    """Run a single evaluation case in offline mode."""
    tmp_dir = tempfile.mkdtemp()
    start = datetime.datetime.now()
    try:
        project_root = Path(tmp_dir) / "p"
        project_root.mkdir()
        _seed_project(project_root, case)

        from tests.fake_provider import FakeAiProvider
        from translation.translation_loop import TranslationLoop

        provider = FakeAiProvider(list(case.get("offline_responses", [])))
        ai_config = _make_fake_ai_config()
        loop = TranslationLoop(
            project_root=project_root,
            ai_config=ai_config,
            target_lang=case.get("target_lang", "vi"),
            source_lang=case.get("source_lang", "en"),
            project_id="eval",
            enable_delta=False,
            quality_guard_level="off",
            max_parallel=1,
        )
        loop.translator._provider = provider
        loop.translator._provider.model_name = "fake-model"
        loop._genre = case.get("genre", "western_fantasy")

        chunks = _build_chunks(case)
        result = await loop.translate_chunks(chunks, file_id="eval")
        assert result is not None, "translate_chunks returned None"

        saved_path = project_root / "translated" / "eval_translated.json"
        saved = json.loads(saved_path.read_text(encoding="utf-8"))
        check_results = _run_checks(saved, case, provider)

        all_pass = all(v["pass"] for v in check_results.values())
        status = "PASS" if all_pass else "FAIL"
        details = "; ".join(
            f"{k}: {v['message']}" for k, v in check_results.items() if not v["pass"]
        )
    except Exception as e:
        status = "FAIL"
        check_results = {}
        details = f"Exception: {type(e).__name__}: {e}"
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    duration = int((datetime.datetime.now() - start).total_seconds() * 1000)
    return {
        "id": case["id"],
        "status": status,
        "checks": check_results,
        "message": details,
        "duration_ms": duration,
    }


async def run_offline(cases):
    """Run all cases offline (sequential)."""
    results = []
    for case in cases:
        r = await run_case_offline(case)
        results.append(r)
    return results


async def run_online(cases):
    """Online mode stub — no real LLM calls."""
    results = []
    for case in cases:
        results.append({
            "id": case["id"],
            "status": "SKIP",
            "checks": {},
            "message": "Online mode: requires project ai_config.json — not yet implemented, skipping.",
            "duration_ms": 0,
        })
    return results


def load_corpus():
    """Load corpus.json from same directory as this script."""
    path = Path(__file__).parent / "corpus.json"
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def print_report(results):
    """Pretty-print report to stdout."""
    print("=== Translation Eval Harness ===")
    passed = sum(1 for r in results if r["status"] == "PASS")
    for r in results:
        n_checks = len(r.get("checks", {}))
        label = f"[{r['status']}] {r['id']}"
        if r["status"] == "PASS":
            print(f"{label:50s} — {n_checks} checks passed")
        elif r["status"] == "SKIP":
            print(f"{label:50s} — {r['message']}")
        else:
            print(f"{label:50s} — FAIL: {r['message']}")
    total = len(results)
    skipped = sum(1 for r in results if r["status"] == "SKIP")
    failed = sum(1 for r in results if r["status"] == "FAIL")
    print("=" * 60)
    print(f"Result: {passed}/{total} PASS")
    if skipped:
        print(f"        {skipped} SKIP")
    if failed:
        print(f"        {failed} FAIL")
    print()


def save_report(results, mode):
    """Save JSON report to eval/reports/<timestamp>_<mode>.json."""
    reports_dir = Path(__file__).parent / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    path = reports_dir / f"{ts}_{mode}.json"
    total = len(results)
    passed = sum(1 for r in results if r["status"] == "PASS")
    report = {
        "mode": mode,
        "timestamp": datetime.datetime.now().isoformat(),
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "cases": results,
    }
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main():
    parser = argparse.ArgumentParser(description="Translation Eval Harness")
    parser.add_argument("--offline", action="store_true", help="run offline evaluation with FakeAiProvider")
    parser.add_argument("--online", action="store_true", help="run online (stub)")
    parser.add_argument("--case", type=str, default="", help="run a single case by id")
    args = parser.parse_args()

    if not args.offline and not args.online:
        parser.print_help()
        sys.exit(1)

    all_cases = load_corpus()
    if args.case:
        matched = [c for c in all_cases if c["id"] == args.case]
        if not matched:
            print(f"Case '{args.case}' not found in corpus.")
            available = [c["id"] for c in all_cases]
            print(f"Available: {', '.join(available)}")
            sys.exit(1)
        cases = matched
    else:
        cases = all_cases

    mode = "offline" if args.offline else "online"

    if args.offline:
        results = asyncio.run(run_offline(cases))
    else:
        results = asyncio.run(run_online(cases))

    print_report(results)
    report_path = save_report(results, mode)
    print(f"Report saved: {report_path}")

    has_fail = any(r["status"] == "FAIL" for r in results)
    sys.exit(1 if (has_fail and mode == "offline") else 0)


if __name__ == "__main__":
    main()
