"""Toplu doğrulama raporu: veritabanındaki tüm binalar için model sapma tablosu (Excel) üretir.

Kullanım:
    python tools/validate_dataset.py                      # ~/.edifice/edifice.db, rapor: ./dogrulama_raporu.xlsx
    python tools/validate_dataset.py --db yol.db --out rapor.xlsx

Veritabanı önce geçici bir kopyaya alınır; asıl dosyaya yazılmaz. Hava verisi yalnız önbellekten okunur (internet
kullanılmaz): uygulamada binalar bir kez açılıp hava verisi indirilmiş olmalıdır. Rapor gizli veri içerir, repoya koymayın."""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
from edifice.db import Store, default_path  # noqa: E402
from edifice.validation_batch import run, summary_text, write_xlsx  # noqa: E402


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):           # Windows konsolu (cp1252) Türkçe karakterde çökmesin
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=str(default_path()))
    ap.add_argument("--out", default="dogrulama_raporu.xlsx")
    args = ap.parse_args(argv)
    src = Path(args.db).expanduser()
    if not src.exists():
        print(f"Veritabanı bulunamadı: {src}")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "kopya.db"
        shutil.copy2(src, copy)
        store = Store(str(copy))
        projects, weather = [], {}
        for bid, _name in store.list_buildings():
            p = store.load_project(bid)
            if p.building.lat is not None and p.building.lon is not None:
                dd = store.load_weather(p.building.lat, p.building.lon)
                if dd:
                    weather[len(projects)] = dd
            projects.append(p)
        store.conn.close()
    rep = run(projects, weather)
    write_xlsx(rep, args.out)
    print(summary_text(rep))
    print(f"\nRapor: {Path(args.out).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
