"""
INI / Properties exporter — exports translated chunks grouped by [Section] with key=value lines.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.ini")


class IniExporter:
    """Exports translated content as .ini / .properties."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        **_ignored,
    ) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        sections: dict[str, list[tuple[str, str, str]]] = {}
        count = 0
        for chunk in chunks:
            translated = chunk.get("translated", False)
            for item in chunk.get("items", []):
                src = item.get("text", "")
                tgt = item.get("translation", "") if translated and item.get("translation") else src
                sec = str(item.get("section") or "")
                raw_key = str(item.get("raw_key") or item.get("key") or f"key_{count}")
                if not sec and "." in raw_key:
                    sec, raw_key = raw_key.split(".", 1)
                sections.setdefault(sec, []).append((raw_key, src, tgt))
                count += 1

        lines: list[str] = []
        for sec, entries in sections.items():
            if sec:
                if lines:
                    lines.append("")
                lines.append(f"[{sec}]")
            for k, src, tgt in entries:
                if mode == "bilingual":
                    lines.append(f"; {src}")
                lines.append(f"{k}={tgt}")

        output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        logger.info(f"INI exported: {output_path} ({count} entries)")
        return output_path
