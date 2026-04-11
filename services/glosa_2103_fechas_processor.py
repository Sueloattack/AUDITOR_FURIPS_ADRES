from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Optional, List

from services.excel_reader import Glosa
from services.parser import get_campo
from schemas import furips1_schema as f1


CAMPO_A_INDICE_F1 = {
    "fecha_ingreso": 79,
    "fecha_egreso": f1.IDX_FECHA_EGRESO,
}


MONTHS = {
    "ENERO": 1,
    "FEBRERO": 2,
    "MARZO": 3,
    "ABRIL": 4,
    "MAYO": 5,
    "JUNIO": 6,
    "JULIO": 7,
    "AGOSTO": 8,
    "SEPTIEMBRE": 9,
    "SETIEMBRE": 9,
    "OCTUBRE": 10,
    "NOVIEMBRE": 11,
    "DICIEMBRE": 12,
}

SUPPORT_KEYWORDS = [
    r"SOPORTES?",
    r"FISIC[OA]",
    r"FOLIO",
    r"\bHC\b",
    r"HISTORIA CLINICA",
    r"SE EVIDENCIA",
    r"EL INGRESO FUE EL DIA",
]

MAGNETIC_KEYWORDS = [r"MAGNETIC[OA]", r"FURIPS", r"FORMULARIO"]

OUT_OF_SCOPE_PATTERNS = [
    r"FECHA DE EVENTO",
    r"EVENTO CATASTROFICO",
    r"ACCIDENTE",
    r"POLIZA",
    r"TIPO DE EVENTO",
    r"CONDICION DEL ACCIDENTADO",
    r"DOCUMENTO FISICO",
]

ESTADOS_EXITOSOS = {"SUBSANADO", "SUBSANADO_FIRME", "SUBSANADO_DEBIL"}
ESTADOS_NEUTROS = {"IGNORAR_FUERA_DE_ALCANCE"}


@dataclass
class Resultado2103Fechas:
    filas_f1: List[List[str]]
    estado: str
    campo_objetivo: Optional[str]
    fecha_actual_detectada: Optional[str]
    fecha_nueva: Optional[str]
    motivo: str
    confianza: str
    fecha_anterior_furips1: Optional[str]
    fecha_nueva_furips1: Optional[str]


class Glosa2103FechasProcessor:
    def aplica_a_glosa(self, glosa: Glosa) -> bool:
        return str(glosa.codigo_glosa or "").strip() == "2103"

    def procesar(self, glosa: Glosa, filas_f1: List[List[str]]) -> Resultado2103Fechas:
        parsed = self._parse_annotation_2103(glosa.descripcion)
        filas_out = [list(fila) for fila in filas_f1]

        if parsed is None:
            return Resultado2103Fechas(
                filas_f1=filas_out,
                estado="IGNORAR_FUERA_DE_ALCANCE",
                campo_objetivo=None,
                fecha_actual_detectada=None,
                fecha_nueva=None,
                motivo="La glosa 2103 no corresponde a fecha de ingreso/egreso de FURIPS1.",
                confianza="alta",
                fecha_anterior_furips1=None,
                fecha_nueva_furips1=None,
            )

        campo_objetivo = parsed["campo_objetivo"]
        fecha_nueva_iso = parsed["fecha_nueva"]
        fecha_anterior = None
        fecha_nueva_f1 = None

        if parsed["estado"] == "SUBSANADO_FIRME" and campo_objetivo in {"fecha_ingreso", "fecha_egreso"} and fecha_nueva_iso:
            row_index = self._find_furips1_row_index(filas_out, glosa.factura)
            if row_index is not None:
                idx_campo = CAMPO_A_INDICE_F1[campo_objetivo]
                fecha_anterior = get_campo(filas_out[row_index], idx_campo)
                fecha_nueva_f1 = self._iso_to_furips1_date(fecha_nueva_iso)
                filas_out[row_index][idx_campo] = fecha_nueva_f1
            else:
                parsed = {
                    **parsed,
                    "estado": "REQUIERE_REVISION",
                    "motivo": "La factura no existe en FURIPS1 para aplicar la correccion de fecha.",
                    "confianza": "baja",
                }

        return Resultado2103Fechas(
            filas_f1=filas_out,
            estado=parsed["estado"],
            campo_objetivo=campo_objetivo,
            fecha_actual_detectada=parsed["fecha_actual_detectada"],
            fecha_nueva=fecha_nueva_iso,
            motivo=parsed["motivo"],
            confianza=parsed["confianza"],
            fecha_anterior_furips1=fecha_anterior,
            fecha_nueva_furips1=fecha_nueva_f1,
        )

    def _find_furips1_row_index(self, filas_f1: List[List[str]], factura: str) -> Optional[int]:
        factura_norm = str(factura).strip()
        for idx, fila in enumerate(filas_f1):
            if get_campo(fila, f1.IDX_FACTURA) == factura_norm:
                return idx
        return None

    def _parse_annotation_2103(self, anotacion: str) -> Optional[dict]:
        text = self._norm_text(anotacion)
        if not text:
            return None

        if any(re.search(pattern, text) for pattern in OUT_OF_SCOPE_PATTERNS):
            if not re.search(r"INGRESO|EGRESO|EGREO|FECHAS DE ATENCION", text):
                return None

        has_ing = "INGRESO" in text
        has_egr = ("EGRESO" in text) or ("EGREO" in text)
        if not (has_ing or has_egr):
            return None

        if has_ing and has_egr:
            return {
                "estado": "NO_SUBSANABLE_AUTOMATICO",
                "campo_objetivo": "ambos",
                "fecha_actual_detectada": None,
                "fecha_nueva": None,
                "motivo": "La glosa menciona ingreso y egreso a la vez; con solo la anotacion no es suficientemente seguro corregir automaticamente ambos campos.",
                "confianza": "baja",
            }

        field = "fecha_ingreso" if has_ing else "fecha_egreso"
        explicit_support = self._nearest_date_after(
            text,
            [
                r"SE EVIDENCIA(?: EN)?(?: FOLIO)?(?: \d+)?",
                r"SOPORTES?(?: \w+){0,6}",
                r"FISIC[OA](?: \w+){0,6}",
                r"\bHC\b(?: \w+){0,6}",
                r"HISTORIA CLINICA(?: \w+){0,6}",
                r"EL INGRESO FUE EL DIA",
            ],
        )
        explicit_magnetic = self._nearest_date_after(text, MAGNETIC_KEYWORDS)

        if explicit_support and explicit_magnetic and explicit_support != explicit_magnetic:
            return {
                "estado": "SUBSANADO_FIRME",
                "campo_objetivo": field,
                "fecha_actual_detectada": explicit_magnetic,
                "fecha_nueva": explicit_support,
                "motivo": "La anotacion trae fecha soporte/fisica/HC explicita y fecha magnetica explicita.",
                "confianza": "alta",
            }

        if explicit_support and not explicit_magnetic:
            return {
                "estado": "SUBSANADO_FIRME",
                "campo_objetivo": field,
                "fecha_actual_detectada": None,
                "fecha_nueva": explicit_support,
                "motivo": "La anotacion trae una fecha soporte/fisica/HC explicita para el campo objetivo.",
                "confianza": "media",
            }

        simple_match = re.search(
            r"(FECHA(?:S)?(?: DE)? (?:INGRESO|EGRESO|EGREO)).*?(SE EVIDENCIA|FOLIO|SOPORTES?|FISIC[OA]|HC).*?((?:20\d{2}[\/\-\s]\d{1,2}[\/\-\s]\d{1,2})|(?:\d{1,2}[\/\-\s]\d{1,2}[\/\-\s]20\d{2})|(?:\d{1,2}\s+DE\s+[A-Z]+\s+20\d{2}))",
            text,
        )
        if simple_match:
            extracted = self._extract_dates_with_pos(simple_match.group(0))
            if extracted:
                return {
                    "estado": "SUBSANADO_FIRME",
                    "campo_objetivo": field,
                    "fecha_actual_detectada": explicit_magnetic,
                    "fecha_nueva": extracted[-1][2],
                    "motivo": "La anotacion trae una fecha soporte explicita asociada al campo objetivo.",
                    "confianza": "media",
                }

        if any(re.search(pattern, text) for pattern in SUPPORT_KEYWORDS):
            return {
                "estado": "NO_SUBSANABLE_AUTOMATICO",
                "campo_objetivo": field,
                "fecha_actual_detectada": explicit_magnetic,
                "fecha_nueva": None,
                "motivo": "La glosa remite a soporte o folio, pero no transcribe una fecha explicita suficientemente clara para corregir automaticamente.",
                "confianza": "media",
            }

        return {
            "estado": "REQUIERE_REVISION",
            "campo_objetivo": field,
            "fecha_actual_detectada": explicit_magnetic,
            "fecha_nueva": None,
            "motivo": "La glosa es de ingreso/egreso, pero no trae una fecha soporte explicita suficientemente clara para corregir automaticamente.",
            "confianza": "baja",
        }

    def _extract_dates_with_pos(self, text: str) -> list[tuple[int, int, str, str]]:
        normalized = self._norm_text(text)
        out: list[tuple[int, int, str, str]] = []

        for match in re.finditer(r"(?<!\d)(20\d{2})[\/\-\s](\d{1,2})[\/\-\s](\d{1,2})(?!\d)", normalized):
            year, month, day = map(int, match.groups())
            if 1 <= month <= 12 and 1 <= day <= 31:
                out.append((match.start(), match.end(), f"{year:04d}-{month:02d}-{day:02d}", match.group(0)))

        for match in re.finditer(r"(?<!\d)(\d{1,2})[\/\-\s](\d{1,2})[\/\-\s](20\d{2})(?!\d)", normalized):
            day, month, year = map(int, match.groups())
            if 1 <= month <= 12 and 1 <= day <= 31:
                out.append((match.start(), match.end(), f"{year:04d}-{month:02d}-{day:02d}", match.group(0)))

        for match in re.finditer(r"(?<!\d)(\d{1,2})\s+DE\s+([A-Z]+)\s+(20\d{2})(?!\d)", normalized):
            day = int(match.group(1))
            month = MONTHS.get(match.group(2))
            year = int(match.group(3))
            if month and 1 <= day <= 31:
                out.append((match.start(), match.end(), f"{year:04d}-{month:02d}-{day:02d}", match.group(0)))

        return sorted(out, key=lambda item: item[0])

    def _nearest_date_after(self, text: str, keyword_patterns: list[str]) -> Optional[str]:
        normalized = self._norm_text(text)
        dates = self._extract_dates_with_pos(normalized)
        best = None
        for pattern in keyword_patterns:
            for match in re.finditer(pattern, normalized):
                pos = match.end()
                for start, _, date_norm, _ in dates:
                    if start >= pos:
                        candidate = (start - pos, start, date_norm)
                        if best is None or candidate < best:
                            best = candidate
                        break
        return best[2] if best else None

    def _iso_to_furips1_date(self, value: str) -> str:
        match = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(value).strip())
        if not match:
            return str(value).strip()
        year, month, day = match.groups()
        return f"{day}/{month}/{year}"

    def _norm_text(self, value: object) -> str:
        text = "" if value is None else str(value).upper()
        text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
        text = re.sub(r"\s+", " ", text).strip()
        return text
