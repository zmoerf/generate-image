"""
watermark.py — Menambahkan timestamp watermark dan thumbnail maps ke gambar hasil generate.

Menggunakan Pillow untuk overlay teks watermark dengan konfigurasi
posisi, ukuran, warna, dan opacity dari config.json, serta menempelkan
thumbnail peta di kiri bawah.
"""

from datetime import datetime
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Pemetaan nama hari dan bulan: Inggris → Indonesia (tanpa bergantung locale sistem)
_HARI_EN_TO_ID = {
    "Monday": "Senin", "Tuesday": "Selasa", "Wednesday": "Rabu", "Thursday": "Kamis",
    "Friday": "Jumat", "Saturday": "Sabtu", "Sunday": "Minggu",
}
_BULAN_EN_TO_ID = {
    "January": "Januari", "February": "Februari", "March": "Maret", "April": "April",
    "May": "Mei", "June": "Juni", "July": "Juli", "August": "Agustus",
    "September": "September", "October": "Oktober", "November": "November", "December": "Desember",
}


def format_datetime_id(dt: datetime, fmt: str) -> str:
    """Format datetime dengan nama hari dan bulan dalam bahasa Indonesia."""
    # Format dulu dengan locale default (biasanya Inggris)
    out = dt.strftime(fmt)
    # Ganti nama hari dan bulan ke Indonesia
    for en, id_name in _HARI_EN_TO_ID.items():
        out = out.replace(en, id_name)
    for en, id_name in _BULAN_EN_TO_ID.items():
        out = out.replace(en, id_name)
    return out


def parse_datetime_id(ts_value: str, fmt: str) -> datetime | None:
    """Parse string tanggal yang mungkin berisi nama hari/bulan Indonesia."""
    # Coba parse langsung (jika teks masih Inggris)
    try:
        return datetime.strptime(ts_value, fmt)
    except ValueError:
        pass
    # Ganti Indonesia → Inggris lalu parse
    value = ts_value
    for id_name, en in {v: k for k, v in _HARI_EN_TO_ID.items()}.items():
        value = value.replace(id_name, en)
    for id_name, en in {v: k for k, v in _BULAN_EN_TO_ID.items()}.items():
        value = value.replace(id_name, en)
    try:
        return datetime.strptime(value, fmt)
    except ValueError:
        return None


# Posisi yang didukung
POSITIONS = {
    "top-left",
    "top-right",
    "top-center",
    "bottom-left",
    "bottom-right",
    "bottom-center",
    "center",
}


def _get_font(size: int, font_name: str | None = None, font_path: str | None = None) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Coba load font TrueType dari nama atau path, lalu fallback."""
    # 1) Coba font eksplisit dari config (nama family)
    if font_name:
        try:
            return ImageFont.truetype(font_name, size)
        except (OSError, IOError):
            # Coba dengan akhiran .ttf jika belum ada
            if not font_name.lower().endswith(".ttf"):
                try:
                    return ImageFont.truetype(f"{font_name}.ttf", size)
                except (OSError, IOError):
                    pass

    # 2) Coba font eksplisit dari config (path)
    if font_path:
        try:
            return ImageFont.truetype(font_path, size)
        except (OSError, IOError):
            pass

    # 3) Coba beberapa font umum di macOS/Linux/Windows
    font_candidates = [
        "Arial",
        "Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:\\Windows\\Fonts\\arial.ttf",
    ]
    for candidate in font_candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, IOError):
            continue

    # 4) Fallback ke default
    return ImageFont.load_default()


def _parse_color(hex_color: str, opacity: int) -> tuple:
    """Parse hex color string ke tuple RGBA."""
    hex_color = hex_color.lstrip("#")
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (r, g, b, opacity)


def _calculate_position(
    position: str,
    img_width: int,
    img_height: int,
    text_width: int,
    text_height: int,
    margin: int = 10,
) -> tuple[int, int]:
    """Hitung koordinat (x, y) berdasarkan posisi yang dipilih."""
    positions_map = {
        "top-left": (margin, margin),
        "top-center": ((img_width - text_width) // 2, margin),
        "top-right": (img_width - text_width - margin, margin),
        "center": ((img_width - text_width) // 2, (img_height - text_height) // 2),
        "bottom-left": (margin, img_height - text_height - margin),
        "bottom-center": (
            (img_width - text_width) // 2,
            img_height - text_height - margin,
        ),
        "bottom-right": (
            img_width - text_width - margin,
            img_height - text_height - margin,
        ),
    }
    return positions_map.get(position, positions_map["bottom-right"])


def add_watermark(image: Image.Image, config: dict, timestamp_text: str = "") -> Image.Image:
    """Tambahkan watermark timestamp ke gambar.

    Args:
        image: Gambar PIL yang akan di-watermark.
        config: Dict dari config.json.
        timestamp_text: Teks timestamp custom. Jika kosong, generate dari config.

    Returns:
        Gambar PIL baru dengan watermark.
    """
    # Tentukan teks watermark (tanggal & waktu) — ikuti timestamp_format; locale Indonesia bila timestamp_locale_id true
    if not timestamp_text:
        fmt = config.get("timestamp_format") or "%A, %d %B %Y %H:%M:%S"
        use_locale_id = config.get("timestamp_locale_id", True)
        dt = datetime.now()
        timestamp_text = format_datetime_id(dt, fmt) if use_locale_id else dt.strftime(fmt)

    # Tambahkan info lokasi/alamat setelah tanggal & waktu (jika diset di config)
    location_text = (config.get("timestamp_location") or "").strip()
    if location_text:
        timestamp_text = f"{timestamp_text}\n{location_text}"

    # Konfigurasi
    position = config.get("timestamp_position", "bottom-right")
    font_size = config.get("timestamp_font_size", 20)
    font_name = (config.get("timestamp_font_name") or "").strip() or "Arial"
    font_path = (config.get("timestamp_font_path") or "").strip() or None
    color_hex = config.get("timestamp_color", "#FFFFFF")
    opacity = config.get("timestamp_opacity", 128)

    # Pastikan gambar dalam mode RGBA
    if image.mode != "RGBA":
        image = image.convert("RGBA")

    # Konfigurasi background watermark (warna & opacity)
    bg_color_hex = config.get("timestamp_bg_color", "#000000")
    bg_opacity = int(config.get("timestamp_bg_opacity", max(160, opacity)))

    # Buat overlay transparan
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    maps_x1 = None

    # Tempel thumbnail maps di kiri bawah (selalu)
    try:
        base_dir = Path(__file__).parent
        maps_path = base_dir / "assets" / "maps.png"
        if maps_path.exists():
            maps_img = Image.open(maps_path).convert("RGBA")

            # Skala thumbnail: max 20% lebar gambar utama
            max_width = int(image.width * 0.2)
            if maps_img.width > max_width:
                new_height = int(maps_img.height * max_width / maps_img.width)
                maps_img = maps_img.resize((max_width, new_height), Image.LANCZOS)

            margin = 10
            mx = margin
            my = image.height - maps_img.height - margin
            maps_x1 = mx + maps_img.width
            overlay.paste(maps_img, (mx, my), maps_img)
    except Exception:
        # Jika gagal load maps, abaikan tanpa menghentikan proses
        pass

    # Font
    font = _get_font(font_size, font_name, font_path)

    # Ukuran teks
    bbox = draw.textbbox((0, 0), timestamp_text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]

    # Posisi awal teks (berdasarkan konfigurasi posisi)
    x, y = _calculate_position(
        position, image.width, image.height, text_width, text_height
    )

    # Jarak teks dari thumbnail maps (horizontal)
    maps_gap = int(config.get("timestamp_maps_gap", 6))
    if maps_x1 is not None:
        min_text_x = maps_x1 + maps_gap
        if x < min_text_x:
            x = min_text_x

    # Padding background di sekitar teks (bisa beda untuk atas/kanan/bawah/kiri)
    pad_top = int(config.get("timestamp_padding_top", 6))
    pad_right = int(config.get("timestamp_padding_right", 6))
    pad_bottom = int(config.get("timestamp_padding_bottom", 6))
    pad_left = int(config.get("timestamp_padding_left", 6))

    rect_y0 = max(0, y - pad_top)
    rect_y1 = min(image.height, y + text_height + pad_bottom)
    rect_x0 = max(0, x - pad_left)
    rect_x1 = min(image.width, x + text_width + pad_right)

    # Gunakan warna background dari config, dengan opacity dari config
    background_rect_color = _parse_color(bg_color_hex, bg_opacity)
    draw.rectangle([rect_x0, rect_y0, rect_x1, rect_y1], fill=background_rect_color)

    # Gambar teks di atas kotak latar
    color = _parse_color(color_hex, opacity)
    draw.text((x, y), timestamp_text, fill=color, font=font)

    # Composite
    watermarked = Image.alpha_composite(image, overlay)

    return watermarked
