import argparse
import json
import logging
import os
import sys


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)
os.chdir(_ROOT)

import config
from schemas import furips1_schema as f1
from schemas import furips2_schema as f2
from services.furips_reacondicionador import reacondicionar_desde_excel
from services.parser import get_campo, parsear_furips


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join("log", "test_gigante_reac.log"), mode="w", encoding="utf-8"),
    ],
)


def _preview_raw(filepath: str, max_lines: int) -> list[str]:
    lineas: list[str] = []
    with open(filepath, "r", encoding="utf-8", errors="replace") as fh:
        for _, linea in zip(range(max_lines), fh):
            lineas.append(linea.rstrip("\n"))
    return lineas


def _preview_f1(filas: list[list[str]], max_rows: int) -> list[dict]:
    vista = []
    for fila in filas[:max_rows]:
        vista.append(
            {
                "factura": get_campo(fila, f1.IDX_FACTURA),
                "fecha_egreso": get_campo(fila, f1.IDX_FECHA_EGRESO),
                "campo_97_total_facturado_quirurgicos": get_campo(fila, 96),
                "campo_98_total_reclamado_quirurgicos": get_campo(fila, 97),
            }
        )
    return vista


def _preview_f2(filas: list[list[str]], max_rows: int) -> list[dict]:
    vista = []
    for fila in filas[:max_rows]:
        vista.append(
            {
                "factura": get_campo(fila, f2.IDX_FACTURA),
                "consecutivo": get_campo(fila, f2.IDX_CONSECUTIVO),
                "tipo": get_campo(fila, f2.IDX_TIPO),
                "codigo": get_campo(fila, f2.IDX_CODIGO),
                "descripcion": get_campo(fila, f2.IDX_DESCRIPCION),
                "cantidad": get_campo(fila, f2.IDX_CANTIDAD),
                "valor_total": get_campo(fila, f2.IDX_VLR_TOTAL),
                "valor_reclamado": get_campo(fila, f2.IDX_VLR_RECLAM),
            }
        )
    return vista


def run_test_gigante_reac(
    modo_target: str = "glosado",
    preview_rows_f1: int = 5,
    preview_rows_f2: int = 15,
    preview_raw_lines: int = 3,
):
    print("--- Iniciando prueba gigante solo de reacondicionamiento ---")
    print(f"--- Modo target FURIPS1: {modo_target} ---")

    ruta_excel = os.path.abspath("testjuanito2.xlsx")
    ruta_f1 = os.path.abspath("FURIPS1_123 - copia - copia.txt")
    ruta_f2 = os.path.abspath("FURIPS2_123 - copia - copia.txt")
    salida_dir = os.path.abspath(os.path.join(config.OUTPUT_DIR, "test_gigante_reacondicionado"))
    salida_reac_dir = os.path.join(salida_dir, "reacondicionado")
    job_id = "test_gigante_reac_only"

    resultado_reac = reacondicionar_desde_excel(
        ruta_excel=ruta_excel,
        ruta_furips1=ruta_f1,
        ruta_furips2=ruta_f2,
        salida_dir=salida_reac_dir,
        job_id=job_id,
        modo_target=modo_target,
        logger_cb=lambda msg, lvl: logging.info(msg),
    )

    ruta_f1_reac = resultado_reac.get("furips1_reacondicionado")
    ruta_f2_reac = resultado_reac.get("furips2_reacondicionado")
    if not ruta_f1_reac or not os.path.exists(ruta_f1_reac):
        raise RuntimeError("No se genero el FURIPS1 reacondicionado.")
    if not ruta_f2_reac or not os.path.exists(ruta_f2_reac):
        raise RuntimeError("No se genero el FURIPS2 reacondicionado.")

    filas_f1 = parsear_furips(ruta_f1_reac, f1.NUM_COLUMNAS) or []
    filas_f2 = parsear_furips(ruta_f2_reac, f2.NUM_COLUMNAS) or []

    print("\n--- Reacondicionamiento completado con exito ---")
    print(json.dumps(
        {
            "furips1_reacondicionado": ruta_f1_reac,
            "furips2_reacondicionado": ruta_f2_reac,
            "filas_f1": len(filas_f1),
            "filas_f2": len(filas_f2),
            "resumen_control": resultado_reac.get("resumen_control"),
        },
        indent=2,
        ensure_ascii=False,
    ))

    print("\n--- Vista FURIPS1 reacondicionado ---")
    print(json.dumps(_preview_f1(filas_f1, preview_rows_f1), indent=2, ensure_ascii=False))

    print("\n--- Vista FURIPS2 reacondicionado ---")
    print(json.dumps(_preview_f2(filas_f2, preview_rows_f2), indent=2, ensure_ascii=False))

    print("\n--- Primeras lineas crudas FURIPS1 ---")
    print(json.dumps(_preview_raw(ruta_f1_reac, preview_raw_lines), indent=2, ensure_ascii=False))

    print("\n--- Primeras lineas crudas FURIPS2 ---")
    print(json.dumps(_preview_raw(ruta_f2_reac, preview_raw_lines), indent=2, ensure_ascii=False))

    print("\n--- Resumen por factura (primeras 10) ---")
    print(json.dumps((resultado_reac.get("resumen_facturas") or [])[:10], indent=2, ensure_ascii=False))

    return resultado_reac


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ejecuta un test gigante solo de reacondicionamiento")
    parser.add_argument("--modo", default="glosado", choices=["glosado", "reclamado", "auto"])
    parser.add_argument("--preview-f1", type=int, default=5)
    parser.add_argument("--preview-f2", type=int, default=15)
    parser.add_argument("--preview-raw", type=int, default=3)
    args = parser.parse_args()
    run_test_gigante_reac(args.modo, args.preview_f1, args.preview_f2, args.preview_raw)