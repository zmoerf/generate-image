#!/usr/bin/env python3
"""
Script untuk merename file foto obat berdasarkan:
1. Nama obat yang terdeteksi dari foto (OCR via EasyOCR)
2. Referensi nama obat di namaobat.txt (fuzzy matching)

Penggunaan:
    python rename_obat.py                    # Mode preview (dry-run)
    python rename_obat.py --execute          # Jalankan rename
    python rename_obat.py --threshold 50     # Ubah threshold kecocokan (default: 50)
"""

import os
import re
import sys
import argparse
from difflib import SequenceMatcher
from pathlib import Path

try:
    import easyocr
except ImportError:
    print("EasyOCR belum terinstall. Jalankan:")
    print("  pip install easyocr")
    sys.exit(1)


def load_nama_obat(filepath: str) -> list[dict]:
    """Load daftar nama obat dari file referensi."""
    obat_list = []
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip().strip('"')
            if not line:
                continue
            # Format: nomor<TAB>nama obat
            parts = line.split("\t", 1)
            if len(parts) == 2:
                try:
                    nomor = int(parts[0])
                    nama = parts[1].strip().strip('"')
                    obat_list.append({"nomor": nomor, "nama": nama})
                except ValueError:
                    # Baris lanjutan (multi-line entry), gabungkan ke entry sebelumnya
                    if obat_list:
                        obat_list[-1]["nama"] += " " + line.strip().strip('"')
    return obat_list


def normalize(text: str) -> str:
    """Normalisasi teks untuk perbandingan."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def similarity_score(a: str, b: str) -> float:
    """Hitung similarity score antara dua string (0-100)."""
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio() * 100


def word_overlap_score(ocr_text: str, nama_obat: str) -> float:
    """Hitung skor berdasarkan berapa banyak kata dari nama obat yang muncul di OCR text."""
    ocr_norm = normalize(ocr_text)
    obat_words = normalize(nama_obat).split()
    if not obat_words:
        return 0

    matched = sum(1 for w in obat_words if w in ocr_norm)
    return (matched / len(obat_words)) * 100


def find_best_match(ocr_text: str, obat_list: list[dict], threshold: float = 50) -> dict | None:
    """Cari nama obat yang paling mirip dari hasil OCR."""
    best_match = None
    best_score = 0

    ocr_lower = normalize(ocr_text)

    for obat in obat_list:
        nama = obat["nama"]

        # Strategi 1: Cek apakah nama obat (atau kata kunci utama) ada langsung di OCR text
        nama_norm = normalize(nama)
        first_word = nama_norm.split()[0] if nama_norm.split() else ""

        # Exact substring match (highest priority)
        if nama_norm in ocr_lower:
            score = 100
        elif first_word and len(first_word) >= 4 and first_word in ocr_lower:
            # Kata pertama cocok → hitung word overlap untuk skor lebih detail
            score = 60 + word_overlap_score(ocr_text, nama) * 0.4
        else:
            # Strategi 2: Word overlap
            overlap = word_overlap_score(ocr_text, nama)
            # Strategi 3: Sequence similarity per segmen OCR
            seq_score = 0
            for segment in ocr_text.split("\n"):
                segment = segment.strip()
                if len(segment) < 3:
                    continue
                s = similarity_score(segment, nama)
                seq_score = max(seq_score, s)

            score = max(overlap * 0.7 + seq_score * 0.3, seq_score)

        if score > best_score:
            best_score = score
            best_match = {**obat, "score": round(score, 1)}

    if best_match and best_match["score"] >= threshold:
        return best_match

    return None


def ocr_image(reader: "easyocr.Reader", filepath: str) -> str:
    """Ekstrak teks dari gambar menggunakan EasyOCR."""
    results = reader.readtext(filepath, detail=0, paragraph=True)
    return "\n".join(results)


def main():
    parser = argparse.ArgumentParser(description="Rename file foto obat berdasarkan OCR + namaobat.txt")
    parser.add_argument("--execute", action="store_true", help="Jalankan rename (default: preview/dry-run)")
    parser.add_argument("--threshold", type=float, default=50, help="Minimum skor kecocokan (0-100, default: 50)")
    parser.add_argument("--dir", type=str, default=".", help="Direktori foto obat")
    parser.add_argument("--ref", type=str, default="namaobat.txt", help="File referensi nama obat")
    args = parser.parse_args()

    work_dir = Path(args.dir).resolve()
    ref_file = work_dir / args.ref

    if not ref_file.exists():
        print(f"File referensi tidak ditemukan: {ref_file}")
        sys.exit(1)

    # Load referensi
    obat_list = load_nama_obat(str(ref_file))
    print(f"Loaded {len(obat_list)} nama obat dari {args.ref}")

    # Cari file gambar yang perlu di-rename (skip yang sudah di-rename berformat "123. Nama.jpeg")
    image_extensions = {".jpg", ".jpeg", ".png", ".webp"}
    already_renamed_pattern = re.compile(r"^\d+\.\s+.+\.\w+$")

    images = []
    for f in sorted(work_dir.iterdir()):
        if f.suffix.lower() in image_extensions:
            if already_renamed_pattern.match(f.name):
                print(f"  [SKIP] {f.name} (sudah di-rename)")
                continue
            images.append(f)

    if not images:
        print("Tidak ada file gambar yang perlu di-rename.")
        return

    print(f"Ditemukan {len(images)} gambar untuk diproses.\n")

    # Inisialisasi EasyOCR
    print("Loading EasyOCR model...")
    reader = easyocr.Reader(["en", "id"], gpu=False, verbose=False)
    print("EasyOCR ready.\n")

    # Track nama yang sudah dipakai (hindari duplikat)
    used_names = set()
    for f in work_dir.iterdir():
        if already_renamed_pattern.match(f.name):
            used_names.add(f.stem)

    results = []
    no_match = []

    for i, img_path in enumerate(images, 1):
        print(f"[{i}/{len(images)}] Processing: {img_path.name}")

        # OCR
        ocr_text = ocr_image(reader, str(img_path))
        print(f"  OCR: {ocr_text[:120]}...")

        # Fuzzy match
        match = find_best_match(ocr_text, obat_list, threshold=args.threshold)

        if match:
            new_name = f"{match['nomor']}. {match['nama']}{img_path.suffix.lower()}"

            # Handle duplikat: tambahkan suffix jika nama sudah dipakai
            base_stem = f"{match['nomor']}. {match['nama']}"
            if base_stem in used_names:
                counter = 2
                while f"{base_stem} ({counter})" in used_names:
                    counter += 1
                new_name = f"{base_stem} ({counter}){img_path.suffix.lower()}"
                base_stem = f"{base_stem} ({counter})"

            used_names.add(base_stem)
            results.append((img_path, new_name, match))
            print(f"  ✓ Match: {match['nama']} (skor: {match['score']})")
            print(f"    → {new_name}")

            # Langsung rename jika mode --execute
            if args.execute:
                new_path = img_path.parent / new_name
                img_path.rename(new_path)
                print(f"  ✓ Renamed!")
        else:
            no_match.append((img_path, ocr_text))
            print(f"  ✗ Tidak ada kecocokan di atas threshold ({args.threshold})")

        print()

    # Summary
    print("=" * 60)
    print(f"HASIL: {len(results)} cocok, {len(no_match)} tidak cocok")
    print("=" * 60)

    if results:
        label = "Sudah di-rename" if args.execute else "Akan di-rename"
        print(f"\n{label}:")
        for old, new, match in results:
            print(f"  {old.name}")
            print(f"    → {new}  (skor: {match['score']})")

    if no_match:
        print("\nTidak cocok (rename manual):")
        for path, ocr in no_match:
            print(f"  {path.name}")
            print(f"    OCR: {ocr[:80]}")

    if args.execute:
        print(f"\nSelesai! {len(results)} file di-rename.")
    elif results:
        print(f"\n** Mode PREVIEW. Jalankan dengan --execute untuk rename. **")


if __name__ == "__main__":
    main()
