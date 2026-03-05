"""Buat template data.xlsx dengan header dan contoh data."""

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment

wb = Workbook()
ws = wb.active
ws.title = "Data"

# Header
headers = ["path_objek", "instruksi", "background", "timestamp", "qty", "brightness", "angle_h", "angle_v"]

header_font = Font(bold=True, color="FFFFFF")
header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")

for col, header in enumerate(headers, 1):
    cell = ws.cell(row=1, column=col, value=header)
    cell.font = header_font
    cell.fill = header_fill
    cell.alignment = Alignment(horizontal="center")

# Contoh data
sample_data = [
    ["objek/sample.png", "tampilkan di atas meja", "", "", 1, "", "", ""],
]
for row_idx, row_data in enumerate(sample_data, 2):
    for col_idx, value in enumerate(row_data, 1):
        ws.cell(row=row_idx, column=col_idx, value=value)

# Atur lebar kolom
col_widths = [25, 30, 30, 20, 8, 12, 15, 15]
for i, width in enumerate(col_widths, 1):
    ws.column_dimensions[chr(64 + i)].width = width

wb.save("data.xlsx")
print("Template data.xlsx berhasil dibuat.")
