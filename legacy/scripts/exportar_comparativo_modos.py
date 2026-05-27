import os
import sys
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.parser import parsear_furips
from schemas import furips1_schema as f1
from schemas import furips2_schema as f2


MODOs = ["glosado", "reclamado", "auto"]


def _contar_lineas(path: str, num_columnas: int) -> int:
    filas = parsear_furips(path, num_columnas) or []
    return len(filas)


def _es_ok(registro: dict) -> bool:
    return bool(registro.get("ok"))


def _escribir_lista(path: str, titulo: str, filas: list[dict]) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(titulo + "\n")
        fh.write("=" * len(titulo) + "\n\n")
        for item in filas:
            fh.write(
                f"factura={item['factura']} | target_tipo={item['target_tipo']} | "
                f"suma_f2={item['sum_f2_valor_resultante']} | target_excel={item['target_excel_valor_objetivo']} | "
                f"ok={item['ok']}\n"
            )


def _autoajustar(ws) -> None:
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            value = "" if cell.value is None else str(cell.value)
            if len(value) > max_len:
                max_len = len(value)
        ws.column_dimensions[col_letter].width = min(max_len + 2, 40)


def main() -> None:
    salida_dir = os.path.join(config.OUTPUT_DIR, "test_gigante_modos")
    os.makedirs(salida_dir, exist_ok=True)

    resultados = {}
    todas_facturas = set()

    for modo in MODOs:
        resultado = reacondicionar_desde_excel(
            ruta_excel="testjuanito2.xlsx",
            ruta_furips1="FURIPS1_123 - copia - copia.txt",
            ruta_furips2="FURIPS2_123 - copia - copia.txt",
            salida_dir=salida_dir,
            job_id=f"test_gigante_{modo}",
            modo_target=modo,
            logger_cb=lambda msg, lvl: None,
        )

        conciliacion = resultado.get("conciliacion_f2", {})
        registros = []
        for factura, data in sorted(conciliacion.items()):
            fila = {
                "factura": factura,
                "target_tipo": data.get("target_tipo", modo),
                "sum_f2_valor_resultante": int(data.get("sum_f2_valor_resultante") or 0),
                "target_excel_valor_objetivo": int(data.get("target_excel_valor_objetivo") or 0),
                "ok": bool(data.get("ok")),
            }
            registros.append(fila)
            todas_facturas.add(factura)

        exitos = [r for r in registros if _es_ok(r)]
        fallos = [r for r in registros if not _es_ok(r)]

        _escribir_lista(
            os.path.join(salida_dir, f"exitos_{modo}.txt"),
            f"FACTURAS EXITOSAS MODO {modo.upper()}",
            exitos,
        )
        _escribir_lista(
            os.path.join(salida_dir, f"fallos_{modo}.txt"),
            f"FACTURAS FALLIDAS MODO {modo.upper()}",
            fallos,
        )

        resultados[modo] = {
            "resultado": resultado,
            "registros": registros,
            "exitos": exitos,
            "fallos": fallos,
            "f1_lines": _contar_lineas(resultado["furips1_reacondicionado"], f1.NUM_COLUMNAS),
            "f2_lines": _contar_lineas(resultado["furips2_reacondicionado"], f2.NUM_COLUMNAS),
        }

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumen"
    bold = Font(bold=True)
    fill_ok = PatternFill("solid", fgColor="C6EFCE")
    fill_fail = PatternFill("solid", fgColor="FFC7CE")

    ws.append([
        "modo",
        "facturas_a_manejar",
        "exitos",
        "fallos",
        "porcentaje_exito",
        "lineas_f1",
        "lineas_f2",
        "archivo_f1",
        "archivo_f2",
        "txt_exitos",
        "txt_fallos",
    ])
    for cell in ws[1]:
        cell.font = bold

    for modo in MODOs:
        data = resultados[modo]
        total = len(data["registros"])
        exitos = len(data["exitos"])
        fallos = len(data["fallos"])
        pct = round((exitos / total) * 100, 2) if total else 0
        ws.append([
            modo,
            data["resultado"].get("resumen_control", {}).get("facturas_a_manejar", total),
            exitos,
            fallos,
            pct,
            data["f1_lines"],
            data["f2_lines"],
            data["resultado"].get("furips1_reacondicionado"),
            data["resultado"].get("furips2_reacondicionado"),
            os.path.join(salida_dir, f"exitos_{modo}.txt"),
            os.path.join(salida_dir, f"fallos_{modo}.txt"),
        ])

    ws_det = wb.create_sheet("Detalle por factura")
    header = ["factura"]
    for modo in MODOs:
        header.extend([
            f"{modo}_ok",
            f"{modo}_target_tipo",
            f"{modo}_suma_f2",
            f"{modo}_target_excel",
        ])
    ws_det.append(header)
    for cell in ws_det[1]:
        cell.font = bold

    por_modo = {modo: {r["factura"]: r for r in resultados[modo]["registros"]} for modo in MODOs}
    for factura in sorted(todas_facturas):
        row = [factura]
        for modo in MODOs:
            item = por_modo[modo].get(factura, {})
            ok = item.get("ok")
            row.extend([
                "OK" if ok else "FAIL",
                item.get("target_tipo", ""),
                item.get("sum_f2_valor_resultante", ""),
                item.get("target_excel_valor_objetivo", ""),
            ])
        ws_det.append(row)

    for row in ws_det.iter_rows(min_row=2):
        for idx, modo in enumerate(MODOs):
            cell = row[1 + idx * 4]
            cell.fill = fill_ok if cell.value == "OK" else fill_fail

    ws_dec = wb.create_sheet("Decision")
    ws_dec.append(["tipo", "valor"])
    for cell in ws_dec[1]:
        cell.font = bold

    resumen_rank = []
    for modo in MODOs:
        data = resultados[modo]
        total = len(data["registros"])
        exitos = len(data["exitos"])
        pct = round((exitos / total) * 100, 2) if total else 0
        resumen_rank.append((modo, exitos, total, pct))
    resumen_rank.sort(key=lambda x: (x[3], x[1]), reverse=True)

    ws_dec.append(["mejor_modo_por_exitos", resumen_rank[0][0] if resumen_rank else ""])
    for modo, exitos, total, pct in resumen_rank:
        ws_dec.append([f"modo_{modo}", f"{exitos}/{total} ({pct}%)"])

    facturas_ganadoras = Counter()
    for factura in sorted(todas_facturas):
        ok_modes = [modo for modo in MODOs if por_modo[modo].get(factura, {}).get("ok")]
        if len(ok_modes) == 1:
            facturas_ganadoras[ok_modes[0]] += 1
    for modo in MODOs:
        ws_dec.append([f"facturas_exclusivas_{modo}", facturas_ganadoras.get(modo, 0)])

    _autoajustar(ws)
    _autoajustar(ws_det)
    _autoajustar(ws_dec)

    ruta_xlsx = os.path.join(salida_dir, "comparativo_modos_reacondicionamiento.xlsx")
    wb.save(ruta_xlsx)

    print(f"COMPARATIVO_XLSX={ruta_xlsx}")
    for modo in MODOs:
        print(
            f"MODO={modo} EXITOS={len(resultados[modo]['exitos'])} FALLOS={len(resultados[modo]['fallos'])} "
            f"TXT_OK={os.path.join(salida_dir, f'exitos_{modo}.txt')} TXT_FAIL={os.path.join(salida_dir, f'fallos_{modo}.txt')}"
        )


if __name__ == "__main__":
    main()