import os
import sys
import argparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import config
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.parser import parsear_furips, get_campo
from schemas import furips2_schema as f2


def main() -> None:
    parser = argparse.ArgumentParser(description="Debug de seleccion FURIPS2 para glosas altas")
    parser.add_argument("--top", type=int, default=5, help="Numero de facturas a mostrar")
    parser.add_argument("--umbral", type=int, default=10_000_000, help="Umbral minimo de glosa")
    args = parser.parse_args()

    salida_dir = os.path.join(config.OUTPUT_DIR, "test_gigante_10m")
    resultado = reacondicionar_desde_excel(
        ruta_excel="testjuanito2.xlsx",
        ruta_furips1="FURIPS1_123 - copia - copia.txt",
        ruta_furips2="FURIPS2_123 - copia - copia.txt",
        salida_dir=salida_dir,
        job_id="test_gigante_10m",
        logger_cb=lambda msg, lvl: None,
    )

    filas = parsear_furips(resultado.get("furips2_reacondicionado"), f2.NUM_COLUMNAS) or []
    resumen = resultado.get("resumen_facturas") or []

    candidatas = [
        x for x in resumen
        if x.get("estado") == "MANEJAR" and int(x.get("valor_glosado") or 0) > args.umbral
    ]
    candidatas = sorted(candidatas, key=lambda x: int(x.get("valor_glosado") or 0), reverse=True)
    top_n = candidatas[: max(1, args.top)]
    detalle_path = os.path.join(salida_dir, f"debug_{len(top_n)}_facturas_umbral_{args.umbral}.txt")

    os.makedirs(salida_dir, exist_ok=True)

    lineas_out = []

    total_ok = 0
    total_fail = 0

    print(f"TOTAL_CANDIDATAS_UMBRAL={len(candidatas)}")
    print(f"MOSTRANDO={len(top_n)}")
    lineas_out.append(f"TOTAL_CANDIDATAS_UMBRAL={len(candidatas)}")
    lineas_out.append(f"MOSTRANDO={len(top_n)}")

    for idx, item in enumerate(top_n, start=1):
        factura = item.get("factura")
        glosado = int(item.get("valor_glosado") or 0)
        lineas = [r for r in filas if get_campo(r, f2.IDX_FACTURA) == factura]
        suma_f2 = sum(int((get_campo(r, f2.IDX_VLR_TOTAL) or "0").strip() or 0) for r in lineas)
        ok = suma_f2 == glosado
        if ok:
            total_ok += 1
        else:
            total_fail += 1

        print("---")
        print(
            f"{idx}) factura={factura} glosado={glosado} lineas={len(lineas)} "
            f"suma_f2={suma_f2} ok={ok}"
        )
        lineas_out.append("---")
        lineas_out.append(
            f"{idx}) factura={factura} glosado={glosado} lineas={len(lineas)} "
            f"suma_f2={suma_f2} ok={ok}"
        )
        for r in lineas[:25]:
            obj = {
                "tipo": get_campo(r, f2.IDX_TIPO),
                "codigo": get_campo(r, f2.IDX_CODIGO),
                "desc": (get_campo(r, f2.IDX_DESCRIPCION) or "")[:100],
                "vlr7": get_campo(r, f2.IDX_VLR_TOTAL),
                "vlr8": get_campo(r, f2.IDX_VLR_RECLAM),
            }
            print(obj)
            lineas_out.append(str(obj))
        if len(lineas) > 25:
            print(f"... {len(lineas) - 25} lineas mas")
            lineas_out.append(f"... {len(lineas) - 25} lineas mas")

    print("---")
    print(f"RESUMEN_OK={total_ok}")
    print(f"RESUMEN_FAIL={total_fail}")
    lineas_out.append("---")
    lineas_out.append(f"RESUMEN_OK={total_ok}")
    lineas_out.append(f"RESUMEN_FAIL={total_fail}")

    with open(detalle_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lineas_out))

    print(f"DETALLE_GUARDADO_EN={detalle_path}")


if __name__ == "__main__":
    main()
