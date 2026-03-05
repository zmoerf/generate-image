# Generate Gambar dengan Gemini API

Script Python untuk batch generate gambar menggunakan Google Gemini API. Menggabungkan gambar objek dengan background, menerapkan instruksi kustom, dan menambahkan watermark timestamp.

## Fitur

- **Batch processing** — Generate banyak gambar sekaligus dari `data.xlsx`
- **Random background** — Pilih background secara random jika tidak dispesifikasi
- **Instruksi berlapis** — Instruksi utama (global) + instruksi per item
- **Konfigurasi kamera** — Atur sudut horizontal & vertikal, tingkat kecerahan
- **Watermark timestamp** — Otomatis, custom per item, atau auto di-generate berurutan (random +1–10 menit)
- **Random default values** — Jika kolom tertentu kosong, otomatis diisi nilai default/random yang masuk akal
- **Resume support** — Lanjutkan dari item terakhir jika proses terputus (berdasarkan `log.log`)
- **Rate limiting** — Delay otomatis antar request dengan retry saat kena limit
- **Logging** — Log detail setiap item (success/fail/skip) ke `log.log` dan debug ke `generation_debug.jsonl`

## Struktur

```
GenerateImage/
├── objek/                # Gambar objek (PNG/JPG)
├── background/           # Gambar background (PNG/JPG)
├── output/               # Hasil generate (subfolder per run)
├── data.xlsx             # Daftar item (Excel)
├── config.json           # Konfigurasi global
├── generate.py           # Script utama
├── prompt_builder.py     # Komposisi prompt
├── watermark.py          # Watermark/timestamp
├── requirements.txt
└── README.md
```

## Cara Kerja Singkat

- `data.xlsx` berisi daftar item yang akan digenerate (satu baris per gambar).
- Untuk setiap baris:
  - Script membaca path objek, opsi background, instruksi tambahan, dan parameter lain.
  - Jika kolom tertentu kosong (timestamp/qty/brightness/angle), script mengisi nilai default atau random.
  - Prompt teks dibangun dari kombinasi instruksi global + per item, termasuk instruksi untuk membersihkan objek yang tidak relevan dari foto background.
  - Gambar objek + background dikirim ke Gemini API untuk digabungkan, dengan hanya menggunakan latar/background dari foto sebagai lingkungan objek utama.
  - Hasil gambar diberi watermark timestamp, lalu disimpan ke subfolder output bertimestamp.
  - Status success/fail/skip dicatat ke `log.log` dan detail teknis ke `generation_debug.jsonl`.

## Setup & Install

1. **Buat dan aktifkan virtual environment (opsional tapi direkomendasikan)**:

```bash
python -m venv venv
source venv/bin/activate  # macOS / Linux
# atau di Windows:
# venv\Scripts\activate
```

2. **Install dependencies**:

```bash
pip install -r requirements.txt
```

3. **Set API key Gemini (pilih salah satu)**:

```bash
# Via environment variable (direkomendasikan)
export GEMINI_API_KEY="your-api-key"

# Atau isi di config.json → "gemini_api_key"
```

4. **Siapkan gambar**:
   - Taruh gambar objek di folder `objek/`
   - Taruh gambar background di folder `background/`

5. **Isi `data.xlsx` sesuai kebutuhan.**

## Cara Menjalankan

Dengan virtualenv aktif:

```bash
python generate.py
```

Script akan:

- Membuat subfolder output baru per run, misalnya `output/20260305_142355/`.
- Melewati (skip) baris yang file objek-nya tidak ditemukan, dan mencatatnya ke `log.log`.
- Menghormati limit rate Gemini API dan melakukan retry saat perlu.

## Format data.xlsx

| Kolom | Wajib | Deskripsi |
|-------|-------|-----------|
| `path_objek` | Ya | Path ke file objek (misal `objek/kucing.png`) |
| `instruksi` | Tidak | Instruksi tambahan per item |
| `background` | Tidak | Path ke background. Kosong = random dari folder `background/` |
| `timestamp` | Tidak | Teks watermark custom. Kosong = auto, berurutan dengan random +1–10 menit |
| `qty` | Tidak | Jumlah duplikasi objek. Kosong = default `1` |
| `brightness` | Tidak | Tingkat penerangan 0-100%. Kosong = random `30–90` |
| `angle_h` | Tidak | Sudut horizontal kamera. Kosong = random dari daftar di bawah |
| `angle_v` | Tidak | Sudut vertikal kamera. Kosong = random dari daftar di bawah |

### Nilai angle_h (Sudut Horizontal)

| Nilai | Deskripsi |
|-------|-----------|
| `front` | Dari depan |
| `45-left` | 45° dari kiri depan |
| `45-right` | 45° dari kanan depan |
| `side-left` | Samping kiri (90°) |
| `side-right` | Samping kanan (90°) |
| `135-left` | 135° dari kiri belakang |
| `135-right` | 135° dari kanan belakang |
| `back` | Dari belakang (180°) |

### Nilai angle_v (Sudut Vertikal)

| Nilai | Deskripsi |
|-------|-----------|
| `top-down` | Dari atas (bird's eye, 90°) |
| `high-angle` | Dari atas miring (~45°) |
| `eye-level` | Sejajar mata (0°) |
| `low-angle` | Dari bawah (~30°) |
| `bottom-up` | Dari bawah mendongak (~60°) |
| `ground-level` | Dari permukaan tanah |

## Config

Edit `config.json` untuk mengubah konfigurasi default. Lihat file untuk detail semua parameter.

## Catatan

- Free tier Gemini API: max **500 request/hari**, **10 request/menit**
- Delay default antar request: 6 detik (bisa diatur di `config.json`)
- Hasil generate disimpan di folder `output/<timestamp_run>/` dengan format `{nama_objek}_{index}.png`
- Log utama tersimpan di `log.log`, detail debug di `generation_debug.jsonl`
