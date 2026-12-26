"""
Ren'Py (.rpy) exporter — exports translated visual novel lines as valid Ren'Py translation script.
"""

import logging
from pathlib import Path

logger = logging.getLogger("novelflow.export.rpy")


def _esc_rpy(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


class RpyExporter:
    """Exports translated content as Ren'Py .rpy translation script."""

    def export(
        self,
        chunks: list[dict],
        output_path: str | Path,
        *,
        mode: str = "translation_only",
        target_lang: str = "vietnamese",
        **_ignored,
    ) -> Path:
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = [f"translate {target_lang} strings:", ""]
        count = 0
        for chunk in chunks:
            translated = chunk.get("translated", False)
            for item in chunk.get("items", []):
                src = item.get("text", "")
                tgt = item.get("translation", "") if translated and item.get("translation") else src
                speaker = item.get("speaker", "")
                if mode == "bilingual" and speaker:
                    lines.append(f"    # {speaker}: {src}")
                lines.append(f'    old "{_esc_rpy(src)}"')
                lines.append(f'    new "{_esc_rpy(tgt)}"')
                lines.append("")
                count += 1

        output_path.write_text("\n".join(lines), encoding="utf-8")
        logger.info(f"Ren'Py exported: {output_path} ({count} entries)")
        return output_path
