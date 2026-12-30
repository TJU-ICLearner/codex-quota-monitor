"""Refresh the generated dashboard template in the standalone Worker."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / "cloudflare" / "worker.js"
BEGIN = "// BEGIN GENERATED DASHBOARD\n"
END = "// END GENERATED DASHBOARD\n"


def main():
    # Building only updates worker.js, even from a fresh checkout.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    from codex_quota.dashboard import render_dashboard_html

    previous = WORKER.read_bytes()
    source = previous.decode("utf-8").replace("\r\n", "\n")
    if source.count(BEGIN) != 1 or source.count(END) != 1:
        raise SystemExit("Expected one generated dashboard block in cloudflare/worker.js")
    before, _, block = source.partition(BEGIN)
    _, separator, after = block.partition(END)
    if not separator:
        raise SystemExit("The generated dashboard markers are out of order")

    html = render_dashboard_html(summary=None, api_url="/api/summary")
    escaped = html.replace("\\", "\\\\").replace("`", "\\`").replace("${", "\\${").replace("\r", "\\r")
    generated = f"{before}{BEGIN}const DASHBOARD_HTML = `{escaped}`;\n{END}{after}".encode("utf-8")
    if generated != previous:
        WORKER.write_bytes(generated)
    print(f"cloudflare/worker.js: {len(generated):,} bytes")


if __name__ == "__main__":
    main()
