import os
import sys
import csv
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.excel_reader import leer_excel_glosas
from services.parser import parsear_furips, get_campo
from schemas import furips2_schema as f2


def _to_int(v) -> int:
    try:
        return int(round(float(str(v or "0").strip() or "0")))
    except Exception:
        return 0


def _es_padre(fila) -> bool:
    return (
        str(get_campo(fila, f2.IDX_TIPO) or "").strip() == f2.CODIGO_PADRE_TIPO_SERVICIO
        and _to_int(get_campo(fila, f2.IDX_CANTIDAD)) == 0
        and _to_int(get_campo(fila, f2.IDX_VLR_TOTAL)) == 0
        and _to_int(get_campo(fila, f2.IDX_VLR_RECLAM)) == 0
    )


def _firma_fila(fila):
    return tuple(str(x or "") for x in fila)


def _firma_padre(fila):
    return (
        str(get_campo(fila, f2.IDX_CONSECUTIVO) or "").strip(),
        str(get_campo(fila, f2.IDX_CODIGO) or "").strip(),
        str(get_campo(fila, f2.IDX_DESCRIPCION) or "").strip(),
    )


def main() -> None:
    salida_dir = os.path.join(config.OUTPUT_DIR, "test_gigante_10m")
    resultado = reacondicionar_desde_excel(
        ruta_excel="testjuanito2.xlsx",
        ruta_furips1="FURIPS1_123 - copia - copia.txt",
        ruta_furips2="FURIPS2_123 - copia - copia.txt",
        salida_dir=salida_dir,
        job_id="test_gigante_10m",
        logger_cb=lambda msg, lvl: None,
    )

    filas_out = parsear_furips(resultado.get("furips2_reacondicionado"), f2.NUM_COLUMNAS) or []
    filas_in = parsear_furips("FURIPS2_123 - copia - copia.txt", f2.NUM_COLUMNAS) or []
    resumen = resultado.get("resumen_facturas") or []

    glosas = leer_excel_glosas("testjuanito2.xlsx", solo_quirurgicas_2108=False, sheet_name="Hoja1")
    glosas_por_factura = defaultdict(list)
    for g in glosas:
        glosas_por_factura[str(g.factura or "").strip()].append(g.datos_extra or {})

    candidatas = [
        x for x in resumen
        if x.get("estado") == "MANEJAR"
    ]
    candidatas = sorted(candidatas, key=lambda x: int(x.get("valor_glosado") or 0), reverse=True)
    top_100 = candidatas[:100]

    salida_csv = os.path.join(salida_dir, "resumen_100_facturas.csv")
    salida_revision_csv = os.path.join(salida_dir, "resumen_100_facturas_revision_manual.csv")
    os.makedirs(salida_dir, exist_ok=True)

    filas_revision = []

    with open(salida_csv, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(
            csvfile,
            fieldnames=[
                "idx",
                "factura",
                "glosado",
                "lineas_out",
                "suma_f2_out",
                "legacy_ok_delta",
                "regla_ok",
                "caso_consec",
                "col7_eq_col8",
                "padres_preservados",
                "exacto_si_menos1",
                "tiene_parcial",
                "tiene_total",
                "tiene_consec_vacio",
                "semaforo",
                "motivo_semaforo",
            ]
        )
        writer.writeheader()

        ok_legacy = 0
        fail_legacy = 0
        ok_regla = 0
        fail_regla = 0
        for idx, item in enumerate(top_100, start=1):
            factura = item.get("factura")
            glosado = int(item.get("valor_glosado") or 0)
            lineas_out = [r for r in filas_out if get_campo(r, f2.IDX_FACTURA) == factura]
            lineas_in = [r for r in filas_in if get_campo(r, f2.IDX_FACTURA) == factura]
            suma_f2 = sum(_to_int(get_campo(r, f2.IDX_VLR_TOTAL)) for r in lineas_out)
            legacy = suma_f2 == glosado

            dets = glosas_por_factura.get(factura, [])
            dets_glosados = [d for d in dets if _to_int(d.get("valor_glosado")) > 0]
            consec_vals = [d.get("consecutivo_item") for d in dets_glosados]
            consec_no_nulos = [c for c in consec_vals if c is not None]

            tiene_menos1_solo = bool(consec_no_nulos) and all(_to_int(c) == -1 for c in consec_no_nulos)
            tiene_parcial = any(_to_int(d.get("valor_aprobado")) > 0 and _to_int(d.get("valor_glosado")) > 0 for d in dets_glosados)
            tiene_total = any(_to_int(d.get("valor_aprobado")) <= 0 and _to_int(d.get("valor_glosado")) > 0 for d in dets_glosados)
            tiene_consec_vacio = any(d.get("consecutivo_item") is None for d in dets_glosados)

            col78 = all(
                str(get_campo(r, f2.IDX_VLR_TOTAL) or "").strip()
                == str(get_campo(r, f2.IDX_VLR_RECLAM) or "").strip()
                for r in lineas_out
            )

            padres_in = Counter(_firma_padre(r) for r in lineas_in if _es_padre(r))
            padres_out = Counter(_firma_padre(r) for r in lineas_out if _es_padre(r))
            padres_ok = all(padres_out.get(k, 0) >= n for k, n in padres_in.items())

            exacto_m1 = "NA"
            if tiene_menos1_solo:
                exacto_m1 = Counter(_firma_fila(r) for r in lineas_in) == Counter(_firma_fila(r) for r in lineas_out)

            if tiene_menos1_solo:
                regla = bool(col78 and padres_ok and exacto_m1 is True)
            else:
                regla = bool(col78 and padres_ok)

            if not regla:
                semaforo = "ROJO"
                motivo = "Fallo de regla base (col7/8, padres o exactitud en caso -1)"
            elif tiene_consec_vacio:
                semaforo = "AMARILLO"
                motivo = "Consecutivo Item vacio en al menos una glosa; conviene revision manual"
            else:
                semaforo = "VERDE"
                motivo = "Sin alertas"

            if legacy:
                ok_legacy += 1
            else:
                fail_legacy += 1

            if regla:
                ok_regla += 1
            else:
                fail_regla += 1

            caso = "-1" if tiene_menos1_solo else "NORMAL"

            writer.writerow({
                "idx": idx,
                "factura": factura,
                "glosado": glosado,
                "lineas_out": len(lineas_out),
                "suma_f2_out": suma_f2,
                "legacy_ok_delta": "✓" if legacy else "✗",
                "regla_ok": "✓" if regla else "✗",
                "caso_consec": caso,
                "col7_eq_col8": "✓" if col78 else "✗",
                "padres_preservados": "✓" if padres_ok else "✗",
                "exacto_si_menos1": exacto_m1,
                "tiene_parcial": "✓" if tiene_parcial else "✗",
                "tiene_total": "✓" if tiene_total else "✗",
                "tiene_consec_vacio": "✓" if tiene_consec_vacio else "✗",
                "semaforo": semaforo,
                "motivo_semaforo": motivo,
            })

            if semaforo in {"AMARILLO", "ROJO"}:
                filas_revision.append({
                    "idx": idx,
                    "factura": factura,
                    "semaforo": semaforo,
                    "motivo_semaforo": motivo,
                    "regla_ok": "✓" if regla else "✗",
                    "legacy_ok_delta": "✓" if legacy else "✗",
                    "caso_consec": caso,
                    "tiene_consec_vacio": "✓" if tiene_consec_vacio else "✗",
                    "tiene_parcial": "✓" if tiene_parcial else "✗",
                    "tiene_total": "✓" if tiene_total else "✗",
                })

    with open(salida_revision_csv, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(
            csvfile,
            fieldnames=[
                "idx",
                "factura",
                "semaforo",
                "motivo_semaforo",
                "regla_ok",
                "legacy_ok_delta",
                "caso_consec",
                "tiene_consec_vacio",
                "tiene_parcial",
                "tiene_total",
            ],
        )
        writer.writeheader()
        writer.writerows(filas_revision)

    verdes = len(top_100) - len(filas_revision)
    amarillos = sum(1 for x in filas_revision if x.get("semaforo") == "AMARILLO")
    rojos = sum(1 for x in filas_revision if x.get("semaforo") == "ROJO")

    print(f"Resumen guardado en: {salida_csv}")
    print(f"Revision manual en: {salida_revision_csv}")
    print(f"Total: {len(top_100)}")
    print(f"LEGACY_OK: {ok_legacy}")
    print(f"LEGACY_FAIL: {fail_legacy}")
    print(f"REGLA_OK: {ok_regla}")
    print(f"REGLA_FAIL: {fail_regla}")
    print(f"SEMAFORO_VERDE: {verdes}")
    print(f"SEMAFORO_AMARILLO: {amarillos}")
    print(f"SEMAFORO_ROJO: {rojos}")


if __name__ == "__main__":
    main()
