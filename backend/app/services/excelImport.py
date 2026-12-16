"""
Lo común de las cargas masivas desde Excel (usuarios, departamentos y ubicaciones):
armar la plantilla y leer el archivo lleno. Cada servicio valida y guarda sus filas.
"""
import io
import unicodedata
import zipfile

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

MAX_FILE_BYTES = 2 * 1024 * 1024
# Un .xlsx es un zip: se limita también lo que ocupa ya descomprimido (el backend tiene 512 MB)
MAX_UNZIPPED_BYTES = 30 * 1024 * 1024

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHEET_CATALOGS = "Catálogos"
SHEET_HELP = "Instrucciones"


def norm(value) -> str:
    """Para comparar textos sin importar mayúsculas, acentos ni espacios de más."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.replace("*", " ").lower().split())


def _cell_text(value) -> str:
    if value is None:
        return ""
    # Excel guarda 12345678 como número; sin esto podría leerse "12345678.0"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value)


def _style_header(ws):
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="0B2879")
        cell.alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 24
    ws.freeze_panes = "A2"


def build_workbook(sheet: str, columns: list, lists: dict, guide_lines: list, max_rows: int) -> bytes:
    """
    columns: [(campo, encabezado, ancho)]; el * del encabezado marca las obligatorias.
    lists: {campo: (título, valores)}. Van en la hoja Catálogos; si el campo es una columna,
    además se vuelve lista desplegable.
    """
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append([header for _, header, _ in columns])
    _style_header(ws)
    for i, (_, _, width) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = width
    # Formato de texto: Excel no quita ceros a la izquierda ni convierte los valores
    for row in ws.iter_rows(min_row=2, max_row=max_rows + 1, max_col=len(columns)):
        for cell in row:
            cell.number_format = "@"

    catalogs = wb.create_sheet(SHEET_CATALOGS)
    catalogs.append([title for title, _ in lists.values()])
    _style_header(catalogs)
    fields = [field for field, _, _ in columns]
    for col, (field, (_, values)) in enumerate(lists.items(), start=1):
        letter = get_column_letter(col)
        catalogs.column_dimensions[letter].width = 32
        for row, value in enumerate(values, start=2):
            # Siempre texto: un nombre que empiece con "=" no debe volverse fórmula
            catalogs.cell(row=row, column=col, value=value).data_type = "s"
        if not values or field not in fields:
            continue
        validation = DataValidation(
            type="list",
            formula1=f"'{SHEET_CATALOGS}'!${letter}$2:${letter}${len(values) + 1}",
            allow_blank=True,
            showErrorMessage=True,
            errorTitle="Valor no válido",
            error="Elige una opción de la lista.",
        )
        target = get_column_letter(fields.index(field) + 1)
        validation.add(f"{target}2:{target}{max_rows + 1}")
        ws.add_data_validation(validation)

    guide = wb.create_sheet(SHEET_HELP)
    guide.column_dimensions["A"].width = 28
    guide.column_dimensions["B"].width = 95
    guide.append(["Columna", "Cómo llenarla"])
    _style_header(guide)
    for line in guide_lines:
        guide.append(line)
    for row in guide.iter_rows(min_row=2, max_col=2):
        row[0].font = Font(bold=True)
        row[1].alignment = Alignment(wrap_text=True, vertical="top")

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()


def _bad_file(detail: str):
    return HTTPException(status_code=400, detail=detail)


def read_rows(content: bytes, sheet: str, columns: list, max_rows: int) -> list:
    """Filas con datos: [(número de fila en Excel, {campo: texto})]."""
    if not content:
        raise _bad_file("El archivo está vacío")
    if len(content) > MAX_FILE_BYTES:
        raise _bad_file("El archivo es demasiado grande (máximo 2 MB)")

    unreadable = "No se pudo leer el archivo. Usa la plantilla y guárdala como Excel (.xlsx), sin contraseña."
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as package:
            unzipped = sum(item.file_size for item in package.infolist())
    except zipfile.BadZipFile:
        raise _bad_file(unreadable)
    if unzipped > MAX_UNZIPPED_BYTES:
        raise _bad_file("El archivo tiene demasiado contenido. Copia los datos a una plantilla nueva.")

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        ws = wb[sheet] if sheet in wb.sheetnames else wb.worksheets[0]
        # Algunos programas guardan mal el tamaño de la hoja; así se lee completa
        ws.reset_dimensions()
        lines = ws.iter_rows(max_col=30, values_only=True)

        by_header = {norm(header): field for field, header, _ in columns}
        positions = {}
        for i, title in enumerate(next(lines, ())):
            field = by_header.get(norm(title))
            if field:
                positions.setdefault(field, i)
        missing = [header.rstrip(" *") for field, header, _ in columns
                   if header.endswith("*") and field not in positions]
        if missing:
            raise _bad_file(
                f"Al archivo le faltan columnas: {', '.join(missing)}. "
                f"Descarga la plantilla de {sheet.lower()} y no cambies los encabezados."
            )

        rows = []
        for number, line in enumerate(lines, start=2):
            data = {field: _cell_text(line[i]) if i < len(line) else "" for field, i in positions.items()}
            if not any(value.strip() for value in data.values()):
                continue
            rows.append((number, data))
            if len(rows) > max_rows:
                raise _bad_file(f"El archivo tiene más de {max_rows} filas. Divídelo en varios archivos.")
    except HTTPException:
        raise
    except Exception as e:  # un Excel dañado puede fallar de muchas formas dentro de openpyxl
        print(f"[IMPORT] No se pudo leer el Excel: {type(e).__name__}")
        raise _bad_file(unreadable)

    if not rows:
        raise _bad_file(f"El archivo no tiene datos. Llena la hoja «{sheet}» de la plantilla.")
    return rows
