from __future__ import annotations

from typing import Any, Dict

from services.post_auditoria_2108_segura import reforzar_post_2108_seguro


def reforzar_post_2108_v2(
    report_path: str,
    furips2_corr_path: str,
    furips2_orig_path: str,
    furips2_reac_path: str,
    facturas_zip_path: str,
    out_report_path: str,
    out_furips2_path: str,
    mode: str = "seguro",
    log_fn=None,
) -> Dict[str, Any]:
    _ = furips2_corr_path
    _ = mode
    return reforzar_post_2108_seguro(
        report_path=report_path,
        furips2_reac_path=furips2_reac_path,
        furips2_orig_path=furips2_orig_path,
        out_report_path=out_report_path,
        out_furips2_path=out_furips2_path,
        facturas_source_path=facturas_zip_path,
        skip_pdf_if_missing=True,
        log_fn=log_fn,
    )