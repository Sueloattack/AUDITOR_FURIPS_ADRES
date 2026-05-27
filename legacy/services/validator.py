"""
Validador de Integridad FURIPS 2 — Paso 2.6.
Verifica cada línea contra el esquema estricto del Anexo Técnico ADRES
antes de escribir el archivo definitivo.
"""
from dataclasses import dataclass, field
from typing import List, Tuple
from schemas import furips2_schema as f2


@dataclass
class ErrorValidacion:
    fila_num: int
    campo_idx: int
    campo_nombre: str
    valor_actual: str
    mensaje: str
    severidad: str  # "ERROR" | "ADVERTENCIA"


@dataclass
class ResultadoValidacion:
    es_valida: bool
    errores: List[ErrorValidacion] = field(default_factory=list)
    advertencias: List[ErrorValidacion] = field(default_factory=list)

    def resumen(self) -> str:
        return (
            f"{'VÁLIDA' if self.es_valida else 'INVÁLIDA'} — "
            f"{len(self.errores)} error(es), {len(self.advertencias)} advertencia(s)"
        )


def validar_fila(fila: List[str], fila_num: int = 0) -> ResultadoValidacion:
    """Valida una sola fila de FURIPS 2 contra el esquema estricto."""
    errores: List[ErrorValidacion] = []
    advertencias: List[ErrorValidacion] = []

    def _agregar(idx, valor, mensaje, severidad="ERROR"):
        e = ErrorValidacion(
            fila_num     = fila_num,
            campo_idx    = idx,
            campo_nombre = f2.get_nombre(idx),
            valor_actual = valor,
            mensaje      = mensaje,
            severidad    = severidad,
        )
        (errores if severidad == "ERROR" else advertencias).append(e)

    for idx, regla in f2.ESQUEMA.items():
        valor = fila[idx].strip() if idx < len(fila) else ""
        nombre = regla["nombre"]
        longitud_max = regla.get("longitud_max", 9999)
        tipo = regla.get("tipo", "alfanumerico")

        # ── Verificar campo requerido ──────────────────────────────────
        if regla.get("requerido") and not valor:
            _agregar(idx, valor, f"Campo '{nombre}' es requerido y está vacío.")
            continue

        # ── Verificar longitud máxima ──────────────────────────────────
        if len(valor) > longitud_max:
            _agregar(idx, valor,
                     f"Campo '{nombre}' supera el máximo de {longitud_max} caracteres "
                     f"(tiene {len(valor)}).")

        # ── Verificar valores permitidos ───────────────────────────────
        if "valores_permitidos" in regla and valor:
            if valor not in regla["valores_permitidos"]:
                _agregar(idx, valor,
                         f"Campo '{nombre}' tiene valor '{valor}' no permitido. "
                         f"Permitidos: {regla['valores_permitidos']}.")

        # ── Verificar tipos de dato ────────────────────────────────────
        if tipo == "numerico_sin_decimales" and valor:
            if "." in valor or "," in valor:
                _agregar(idx, valor,
                         f"Campo '{nombre}' NO puede tener decimales (valor: '{valor}'). "
                         f"El Anexo Técnico ADRES prohíbe decimales en campos de valor.")
            elif not valor.lstrip("-").isdigit():
                _agregar(idx, valor,
                         f"Campo '{nombre}' debe ser un número entero (valor: '{valor}').",
                         "ADVERTENCIA")

        if tipo == "numerico" and valor:
            if not valor.lstrip("-").isdigit():
                _agregar(idx, valor,
                         f"Campo '{nombre}' debe ser numérico (valor: '{valor}').",
                         "ADVERTENCIA")

        if tipo == "numerico_mayor_o_cero" and valor:
            try:
                num = float(valor)
                if num < 0:
                    _agregar(idx, valor,
                             f"Campo '{nombre}' debe ser mayor o igual a 0 (valor: '{valor}').")
            except ValueError:
                _agregar(idx, valor,
                         f"Campo '{nombre}' debe ser numérico (valor: '{valor}').")

    return ResultadoValidacion(
        es_valida    = len(errores) == 0,
        errores      = errores,
        advertencias = advertencias,
    )


def validar_todas_las_filas(
    filas: List[List[str]],
) -> Tuple[bool, List[ResultadoValidacion]]:
    """
    Valida todas las filas de un FURIPS 2.

    Returns:
        Tuple (archivo_es_valido, lista_de_resultados_por_fila)
    """
    resultados = []
    archivo_valido = True
    for num, fila in enumerate(filas, start=1):
        res = validar_fila(fila, num)
        resultados.append(res)
        if not res.es_valida:
            archivo_valido = False
    return archivo_valido, resultados


def contar_errores(resultados: List[ResultadoValidacion]) -> dict:
    total_errores = sum(len(r.errores) for r in resultados)
    total_ads = sum(len(r.advertencias) for r in resultados)
    filas_invalidas = sum(1 for r in resultados if not r.es_valida)
    return {
        "total_filas": len(resultados),
        "filas_invalidas": filas_invalidas,
        "total_errores": total_errores,
        "total_advertencias": total_ads,
    }
