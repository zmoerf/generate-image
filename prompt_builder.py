"""
prompt_builder.py — Komposisi prompt untuk Gemini API.

Menggabungkan instruksi utama, instruksi tambahan, instruksi per item,
parameter brightness & angle, serta gambar objek dan background
menjadi list `contents` siap kirim ke generate_content().
"""

from PIL import Image


# Mapping deskripsi untuk angle_h
ANGLE_H_DESC = {
    "front": "dari depan",
    "45-left": "45 derajat dari kiri depan",
    "45-right": "45 derajat dari kanan depan",
    "side-left": "dari samping kiri (90 derajat)",
    "side-right": "dari samping kanan (90 derajat)",
    "135-left": "135 derajat dari kiri belakang",
    "135-right": "135 derajat dari kanan belakang",
    "back": "dari belakang (180 derajat)",
}

# Mapping deskripsi untuk angle_v
ANGLE_V_DESC = {
    "top-down": "dari atas (bird's eye view, 90 derajat)",
    "high-angle": "dari atas miring (sekitar 45 derajat ke bawah)",
    "eye-level": "sejajar mata / sejajar objek",
    "low-angle": "dari bawah miring (sekitar 30 derajat ke atas)",
    "bottom-up": "dari bawah mendongak (sekitar 60 derajat ke atas)",
    "ground-level": "dari permukaan tanah",
}


def build_prompt_text(config: dict, item: dict) -> str:
    """Bangun teks prompt dari config + item CSV.

    Args:
        config: Dict dari config.json.
        item: Dict dari satu baris data.csv.

    Returns:
        String prompt gabungan.
    """
    parts = []

    # 1. Instruksi utama
    instruksi_utama = config.get("instruksi_utama", "")
    if instruksi_utama:
        parts.append(instruksi_utama)

    # 2. Instruksi tambahan global
    instruksi_tambahan = config.get("instruksi_tambahan", "")
    if instruksi_tambahan:
        parts.append(instruksi_tambahan)

    # 3. Instruksi khusus penggunaan background:
    #    jika pada foto background ada objek lain yang tidak relevan,
    #    bersihkan/hilangkan objek tersebut dan hanya gunakan latar/background.
    parts.append(
        "Jika pada foto background terdapat objek lain yang tidak relevan, hilangkan atau bersihkan objek-objek tersebut dan hanya gunakan latar/background dari foto sebagai lingkungan untuk menempatkan objek utama."
    )

    # 4. Instruksi per item
    instruksi_item = item.get("instruksi", "")
    if instruksi_item:
        parts.append(f"Instruksi tambahan: {instruksi_item}")

    # 5. Qty (jumlah duplikasi objek)
    qty = item.get("qty") or "1"
    try:
        qty = int(qty)
    except ValueError:
        qty = 1
    if qty > 1:
        parts.append(f"Tampilkan {qty} buah objek yang sama dalam foto.")

    # 6. Brightness
    brightness = item.get("brightness") or config.get("default_brightness", 70)
    parts.append(f"Tingkat penerangan/kecerahan: {brightness}%.")

    # 7. Angle horizontal
    angle_h = item.get("angle_h") or config.get("default_angle_h", "front")
    angle_h_desc = ANGLE_H_DESC.get(angle_h, angle_h)
    parts.append(f"Sudut horizontal kamera: {angle_h_desc}.")

    # 8. Angle vertikal
    angle_v = item.get("angle_v") or config.get("default_angle_v", "eye-level")
    angle_v_desc = ANGLE_V_DESC.get(angle_v, angle_v)
    parts.append(f"Sudut vertikal kamera: {angle_v_desc}.")

    return "\n".join(parts)


def build_contents(config: dict, item: dict, objek_path: str, bg_path: str) -> list:
    """Bangun list contents untuk Gemini API generate_content().

    Args:
        config: Dict dari config.json.
        item: Dict dari satu baris data.csv.
        objek_path: Path absolut ke file gambar objek.
        bg_path: Path absolut ke file gambar background.

    Returns:
        List berisi [prompt_text, image_objek, image_background].
    """
    prompt_text = build_prompt_text(config, item)

    # Load gambar
    image_objek = Image.open(objek_path)
    image_bg = Image.open(bg_path)

    return [prompt_text, image_objek, image_bg]
