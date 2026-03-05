"""
generate.py — Script utama untuk batch generate gambar menggunakan Gemini API.

Alur:
1. Load config.json + environment variable
2. Baca data.csv
3. Untuk setiap item: compose prompt → kirim ke Gemini → watermark → simpan
4. Rate limiting & resume support
"""

import csv
import json
import os
import random
import sys
import time
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

from google import genai
from google.genai import types
from openpyxl import load_workbook
from PIL import Image

from prompt_builder import ANGLE_H_DESC, ANGLE_V_DESC, build_contents, build_prompt_text
from watermark import add_watermark, format_datetime_id, parse_datetime_id

# ─── Constants ───────────────────────────────────────────────────────────────

BASE_DIR = Path(__file__).parent
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
LOG_FIELDNAMES = ["row", "path_objek", "background_used", "status", "error", "output_file", "timestamp"]
MAX_RETRIES = 3
MAIN_LOG_PATH = BASE_DIR / "log.log"
DEBUG_LOG_PATH = BASE_DIR / "generation_debug.jsonl"


# ─── Helpers ─────────────────────────────────────────────────────────────────

def load_config() -> dict:
    """Load config.json dan override dengan environment variables."""
    config_path = BASE_DIR / "config.json"
    if not config_path.exists():
        print("[ERROR] config.json tidak ditemukan.")
        sys.exit(1)

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    # Environment variable override untuk API key
    env_key = os.environ.get("GEMINI_API_KEY")
    if env_key:
        config["gemini_api_key"] = env_key
        config["_api_key_source"] = "env"
    else:
        config["_api_key_source"] = "config"

    return config


def load_excel(xlsx_path: Path) -> list[dict]:
    """Baca data.xlsx ke list of dict.

    Baris pertama = header, baris selanjutnya = data.
    Sel kosong dikonversi ke string kosong.
    """
    if not xlsx_path.exists():
        print(f"[ERROR] {xlsx_path} tidak ditemukan.")
        sys.exit(1)

    wb = load_workbook(xlsx_path, read_only=True)
    ws = wb.active

    rows = list(ws.iter_rows(values_only=True))
    if len(rows) < 2:
        print("[ERROR] data.xlsx kosong atau hanya berisi header.")
        sys.exit(1)

    headers = [str(h).strip() if h else "" for h in rows[0]]
    items = []
    for row in rows[1:]:
        # Skip baris yang sepenuhnya kosong
        if all(cell is None or str(cell).strip() == "" for cell in row):
            continue
        item = {}
        for h, val in zip(headers, row):
            item[h] = str(val).strip() if val is not None else ""
        items.append(item)

    wb.close()
    return items


def preprocess_items(config: dict, items: list[dict]) -> list[dict]:
    """Isi nilai default/random untuk kolom kosong pada data.xlsx.

    - timestamp: jika kosong, generate berurutan dengan penambahan random 1–10 menit
    - qty: jika kosong, di-set ke "1"
    - brightness: jika kosong, random 30–90
    - angle_h: jika kosong, random dari ANGLE_H_DESC
    - angle_v: jika kosong, random dari ANGLE_V_DESC
    """
    fmt = config.get("timestamp_format") or "%A, %d %B %Y %H:%M:%S"
    use_locale_id = config.get("timestamp_locale_id", True)
    prev_ts_dt: datetime | None = None

    angle_h_choices = list(ANGLE_H_DESC.keys())
    angle_v_choices = list(ANGLE_V_DESC.keys())

    for item in items:
        # Timestamp
        ts_value = (item.get("timestamp") or "").strip()
        if not ts_value:
            if prev_ts_dt is None:
                prev_ts_dt = datetime.now()
            else:
                delta_minutes = random.randint(1, 10)
                prev_ts_dt = prev_ts_dt + timedelta(minutes=delta_minutes)
            item["timestamp"] = format_datetime_id(prev_ts_dt, fmt) if use_locale_id else prev_ts_dt.strftime(fmt)
        else:
            # Jika user mengisi sendiri, coba pakai sebagai anchor berikutnya
            prev_ts_dt = parse_datetime_id(ts_value, fmt) if use_locale_id else None
            if prev_ts_dt is None:
                try:
                    prev_ts_dt = datetime.strptime(ts_value, fmt)
                except ValueError:
                    prev_ts_dt = None

        # Qty default 1 jika kosong
        qty_val = (item.get("qty") or "").strip()
        if not qty_val:
            item["qty"] = "1"

        # Brightness random 30–90 jika kosong
        brightness_val = (item.get("brightness") or "").strip()
        if not brightness_val:
            item["brightness"] = str(random.randint(30, 90))

        # Angle horizontal random jika kosong
        angle_h_val = (item.get("angle_h") or "").strip()
        if not angle_h_val and angle_h_choices:
            item["angle_h"] = random.choice(angle_h_choices)

        # Angle vertikal random jika kosong
        angle_v_val = (item.get("angle_v") or "").strip()
        if not angle_v_val and angle_v_choices:
            item["angle_v"] = random.choice(angle_v_choices)

    return items


def get_background_files(bg_dir: Path) -> list[Path]:
    """Ambil semua file gambar dari folder background/."""
    if not bg_dir.exists():
        return []
    return [
        f for f in bg_dir.iterdir()
        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
    ]


def pick_background(item: dict, bg_files: list[Path]) -> Path:
    """Tentukan background: dari CSV atau random dari folder."""
    bg_value = (item.get("background") or "").strip()

    if bg_value:
        bg_path = BASE_DIR / bg_value
        if bg_path.exists():
            return bg_path
        print(f"  [WARN] Background '{bg_value}' tidak ditemukan, pakai random.")

    if not bg_files:
        print("[ERROR] Tidak ada file background di folder background/.")
        sys.exit(1)

    return random.choice(bg_files)


def get_timestamp_text(item: dict, config: dict) -> str:
    """Tentukan teks timestamp: dari item (sudah format dari config) atau generate dari config."""
    ts_value = (item.get("timestamp") or "").strip()
    if ts_value:
        return ts_value
    fmt = config.get("timestamp_format") or "%A, %d %B %Y %H:%M:%S"
    use_locale_id = config.get("timestamp_locale_id", True)
    dt = datetime.now()
    return format_datetime_id(dt, fmt) if use_locale_id else dt.strftime(fmt)


def load_completed_log(log_path: Path) -> set[str]:
    """Baca log untuk resume support — return set path_objek yang sudah sukses."""
    completed = set()
    if not log_path.exists():
        return completed
    with open(log_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row.get("status") == "success":
                completed.add(row.get("path_objek", ""))
    return completed


def append_log(log_path: Path, log_entry: dict, write_header: bool = False):
    """Append satu entry ke generation_log.csv."""
    mode = "a" if log_path.exists() and not write_header else "w"
    with open(log_path, mode, newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_FIELDNAMES)
        if write_header or mode == "w":
            writer.writeheader()
        writer.writerow(log_entry)


def append_debug_log(entry: dict):
    """Append satu baris debug ke generation_debug.jsonl."""
    full_entry = {
        "time": datetime.now().isoformat(),
        **entry,
    }
    try:
        with open(DEBUG_LOG_PATH, "a", encoding="utf-8") as f:
            json.dump(full_entry, f, ensure_ascii=False)
            f.write("\n")
    except Exception as e:
        print(f"[WARN] Gagal menulis debug log: {e}")


def generate_output_filename(item: dict, row_idx: int, output_dir: Path) -> Path:
    """Generate nama file output berdasarkan nama objek + index."""
    objek_name = Path(item.get("path_objek", "unknown")).stem
    filename = f"{objek_name}_{row_idx:04d}.png"
    return output_dir / filename


# ─── Validation ──────────────────────────────────────────────────────────────

def validate_inputs(config: dict, items: list[dict], bg_files: list[Path]):
    """Validasi awal sebelum mulai generate."""
    errors = []

    # API key
    if not config.get("gemini_api_key"):
        errors.append("API key belum di-set. Isi 'gemini_api_key' di config.json atau set env var GEMINI_API_KEY.")

    # Cek background folder
    needs_random_bg = any(not (item.get("background") or "").strip() for item in items)
    if needs_random_bg and not bg_files:
        errors.append("Ada item tanpa background spesifik, tapi folder background/ kosong.")

    if errors:
        print("[VALIDATION ERROR]")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)

    print(f"[OK] Validasi berhasil: {len(items)} item, {len(bg_files)} background tersedia.")


# ─── Main ────────────────────────────────────────────────────────────────────

def generate_image_with_retry(client, model: str, contents: list, max_retries: int = MAX_RETRIES):
    """Kirim request ke Gemini API dengan retry untuk rate limit."""
    for attempt in range(1, max_retries + 1):
        try:
            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_modalities=["TEXT", "IMAGE"],
                ),
            )
            return response
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "RESOURCE_EXHAUSTED" in error_str:
                wait = 2 ** attempt * 5  # 10s, 20s, 40s
                print(f"  [RATE LIMIT] Attempt {attempt}/{max_retries}. Tunggu {wait}s...")
                time.sleep(wait)
            else:
                raise
    raise Exception(f"Gagal setelah {max_retries} retry (rate limit).")


def extract_image_from_response(response) -> Image.Image | None:
    """Ekstrak gambar dari response Gemini API sebagai PIL Image."""
    if not response or not getattr(response, "candidates", None):
        return None

    candidates = response.candidates
    if not candidates:
        return None

    content = getattr(candidates[0], "content", None)
    parts = getattr(content, "parts", []) if content is not None else []

    for part in parts:
        inline = getattr(part, "inline_data", None)
        if inline is None:
            continue

        # 1) Coba helper library jika ada dan hasilnya sudah PIL.Image
        if hasattr(part, "as_pil_image"):
            img = part.as_pil_image()
            if isinstance(img, Image.Image):
                return img

        if hasattr(part, "as_image"):
            img = part.as_image()
            if isinstance(img, Image.Image):
                return img

        # 2) Fallback: buka dari bytes inline_data dengan PIL
        data = getattr(inline, "data", None)
        if data is not None:
            try:
                return Image.open(BytesIO(data))
            except Exception:
                continue

    return None


def summarize_response_for_log(response) -> dict:
    """Ambil ringkasan ringan dari response untuk debug log (tanpa data biner besar)."""
    summary: dict[str, object] = {}
    try:
        candidates = getattr(response, "candidates", None) or []
        summary["num_candidates"] = len(candidates)
        if candidates:
            cand = candidates[0]
            summary["finish_reason"] = getattr(cand, "finish_reason", None)
            texts = []
            has_image = False
            content = getattr(cand, "content", None)
            parts = getattr(content, "parts", []) if content is not None else []
            for part in parts:
                text = getattr(part, "text", None)
                if text:
                    texts.append(text[:200])
                if getattr(part, "inline_data", None) is not None:
                    has_image = True
            if texts:
                summary["texts"] = texts
            summary["has_image"] = has_image
    except Exception as e:
        summary["error"] = f"failed_to_summarize_response: {e}"
    return summary


def main():
    print("=" * 60)
    print("  Generate Gambar dengan Gemini API")
    print("=" * 60)

    # 1. Load config
    config = load_config()
    model = config.get("model", "gemini-2.5-flash-image")
    # Folder dasar output (misal: ./output)
    base_output_dir = BASE_DIR / config.get("output_dir", "output")
    base_output_dir.mkdir(exist_ok=True)
    # Subfolder per-run dengan nama timestamp agar rapi dan terpisah
    run_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_dir = base_output_dir / run_timestamp
    output_dir.mkdir(exist_ok=True)
    rate_limit_delay = config.get("rate_limit_delay", 6)

    # Debug log: startup & sumber API key
    append_debug_log({
        "event": "startup",
        "model": model,
        "api_key_source": config.get("_api_key_source", "unknown"),
        "api_key_prefix": (config.get("gemini_api_key") or "")[:6] + "..." if config.get("gemini_api_key") else "",
    })

    # 2. Load data
    items = load_excel(BASE_DIR / "data.xlsx")
    items = preprocess_items(config, items)
    bg_files = get_background_files(BASE_DIR / "background")

    # 3. Validasi
    validate_inputs(config, items, bg_files)

    # 4. Init Gemini client
    client = genai.Client(api_key=config["gemini_api_key"])
    append_debug_log({
        "event": "client_init",
        "model": model,
        "api_key_source": config.get("_api_key_source", "unknown"),
    })

    # 5. Resume support (log utama di log.log)
    log_path = MAIN_LOG_PATH
    completed = load_completed_log(log_path)
    write_header = not log_path.exists()

    # 6. Counters
    total = len(items)
    success_count = 0
    fail_count = 0
    skip_count = 0

    print(f"\nMemulai generate {total} item...\n")

    for idx, item in enumerate(items, 1):
        current_stage = "start_item"
        path_objek = (item.get("path_objek") or "").strip()
        print(f"[{idx}/{total}] {path_objek}")

        # Skip jika sudah sukses sebelumnya
        if path_objek in completed:
            print("  [SKIP] Sudah sukses sebelumnya.")
            skip_count += 1
            continue

        # Skip jika file objek tidak ditemukan, tapi tetap tulis ke log
        objek_path_full = BASE_DIR / path_objek if path_objek else None
        if not objek_path_full or not objek_path_full.exists():
            skip_message = f"File objek '{path_objek}' tidak ditemukan. Item di-skip."
            print(f"  [SKIP] {skip_message}")
            append_log(log_path, {
                "row": idx,
                "path_objek": path_objek,
                "background_used": "",
                "status": "skip",
                "error": skip_message,
                "output_file": "",
                "timestamp": datetime.now().isoformat(),
            }, write_header=write_header)
            write_header = False
            skip_count += 1
            continue

        try:
            # a. Tentukan background
            current_stage = "pick_background"
            bg_path = pick_background(item, bg_files)
            print(f"  Background: {bg_path.name}")

            # b. Tentukan timestamp
            current_stage = "get_timestamp"
            timestamp_text = get_timestamp_text(item, config)

            # c. Bangun prompt + contents
            current_stage = "build_contents"
            contents = build_contents(config, item, str(objek_path_full), str(bg_path))

            # d. Preview prompt
            current_stage = "build_prompt_text"
            prompt_text = build_prompt_text(config, item)
            print(f"  Prompt: {prompt_text[:80]}...")

            # e. Kirim ke Gemini API
            current_stage = "call_gemini_api"
            print("  Mengirim ke Gemini API...")
            append_debug_log({
                "event": "request",
                "row": idx,
                "stage": current_stage,
                "model": model,
                "path_objek": path_objek,
                "background": str(bg_path),
                "prompt": prompt_text,
            })
            response = generate_image_with_retry(client, model, contents)
            append_debug_log({
                "event": "response",
                "row": idx,
                "stage": current_stage,
                "model": model,
                "path_objek": path_objek,
                "background": str(bg_path),
                "response_summary": summarize_response_for_log(response),
            })

            # f. Ekstrak gambar
            current_stage = "extract_image"
            result_image = extract_image_from_response(response)
            if result_image is None:
                raise Exception("Gemini API tidak mengembalikan gambar.")

            # g. Tambahkan watermark
            current_stage = "add_watermark"
            watermarked = add_watermark(result_image, config, timestamp_text)

            # h. Simpan
            current_stage = "save_output"
            output_file = generate_output_filename(item, idx, output_dir)
            watermarked.save(str(output_file), "PNG")
            print(f"  [SUCCESS] Disimpan: {output_file.name}")

            # i. Log
            append_log(log_path, {
                "row": idx,
                "path_objek": path_objek,
                "background_used": bg_path.name,
                "status": "success",
                "error": "",
                "output_file": output_file.name,
                "timestamp": datetime.now().isoformat(),
            }, write_header=write_header)
            write_header = False

            success_count += 1

        except Exception as e:
            append_debug_log({
                "event": "error",
                "row": idx,
                "stage": current_stage,
                "model": model,
                "path_objek": path_objek,
                "error": str(e),
            })
            error_message = f"[{current_stage}] {e}"
            print(f"  [FAIL] {error_message}")
            fail_count += 1

            append_log(log_path, {
                "row": idx,
                "path_objek": path_objek,
                "background_used": "",
                "status": "fail",
                "error": error_message,
                "output_file": "",
                "timestamp": datetime.now().isoformat(),
            }, write_header=write_header)
            write_header = False

        # Rate limiting (kecuali item terakhir)
        if idx < total:
            print(f"  Delay {rate_limit_delay}s...")
            time.sleep(rate_limit_delay)

    # Summary
    print("\n" + "=" * 60)
    print("  SUMMARY")
    print("=" * 60)
    print(f"  Total   : {total}")
    print(f"  Success : {success_count}")
    print(f"  Failed  : {fail_count}")
    print(f"  Skipped : {skip_count}")
    print(f"  Log     : {log_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()
