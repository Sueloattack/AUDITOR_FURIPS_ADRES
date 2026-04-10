#!/usr/bin/env python3
"""
Ruta propuesta para 2108 procedimientos: REARMADO DE BLOQUE COMPLETO
sobre el FURIPS2 reacondicionado.

Objetivo:
- NO reconstruir toda la factura.
- SÍ rearmar el bloque quirúrgico completo cuando el físico y/o el Excel
  indican un padre quirúrgico y un honorario cirujano, y el reacondicionado
  ya dejó las líneas valorizadas del caso.
- Trabajar sobre el reacondicionado como base económica.
- Usar porcentajes / grupos / renombres desde MySQL (inyectados por funciones externas).

Esta versión está pensada para integrarse a tu pipeline, no como reemplazo directo
de tu app web.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple, Callable, Any
import re


@dataclass
class Decision2108Proc:
    factura: str
    padre_soat: str
    honorario_cirujano: str
    grupo_quirurgico: str
    porcentaje: int
    evidencia_fisico: str
    fuente_padre: str
    fuente_honorario: str
    confidence: str


@dataclass
class BlockComponent:
    role: str           # padre, cirujano, anestesia, ayudantia, sala, materiales
    code: str
    description: str
    amount: int


@dataclass
class BlockRearmResult:
    estado: str
    motivo: str
    block_rows: List[List[str]] = field(default_factory=list)
    reglas: List[str] = field(default_factory=list)


# ---- utilidades genéricas ----

def _norm(s: object) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().upper())


def _to_int(x: object) -> int:
    try:
        return int(float(str(x or 0).replace(",", ".")))
    except Exception:
        return 0


def _get(row: List[str], idx: int) -> str:
    try:
        return str(row[idx] or "")
    except Exception:
        return ""


# ---- índices FURIPS2 esperados ----
IDX_FACTURA = 0
IDX_CONSEC = 1
IDX_TIPO = 2
IDX_CODIGO = 3
IDX_DESCRIPCION = 4
IDX_CANTIDAD = 5
IDX_VU = 6
IDX_VTF = 7
IDX_VTR = 8


# ---- algoritmo principal ----

class Rearmador2108Procedimientos:
    """
    El enfoque correcto para 2108 procedimientos no es:
      crear solo padre + cirujano
    sino:
      rearmar el bloque completo que el físico exige, pero usando como base
      las líneas valorizadas ya existentes en el reacondicionado.

    Para eso necesita funciones externas del proyecto:
    - obtener_datos_honorario(codigo_padre)
    - obtener_tarifa(codigo_honorario, anio)
    - buscar_renombre(codigo)
    - detectar_porcentaje(valor_cobrado, tarifa, prefijo)
    - obtener_codigos_grupo(grupo)
    """

    def __init__(
        self,
        obtener_datos_honorario_fn: Callable[[str], Optional[Dict[str, Any]]],
        obtener_tarifa_fn: Callable[[str, str], Optional[Dict[str, Any]]],
        buscar_renombre_fn: Callable[[str], Optional[Dict[str, Any]]],
        detectar_porcentaje_fn: Callable[[int, Optional[Dict[str, Any]], str], Tuple[int, str]],
        obtener_codigos_grupo_fn: Callable[[str], set],
    ):
        self.obtener_datos_honorario = obtener_datos_honorario_fn
        self.obtener_tarifa = obtener_tarifa_fn
        self.buscar_renombre = buscar_renombre_fn
        self.detectar_porcentaje = detectar_porcentaje_fn
        self.obtener_codigos_grupo = obtener_codigos_grupo_fn

    def rearmar_desde_reacondicionado(
        self,
        factura: str,
        filas_reac: List[List[str]],
        decision: Decision2108Proc,
        anio: str,
    ) -> BlockRearmResult:
        """
        Reglas:
        1. El reacondicionado es la base económica.
        2. Si el físico exige padre + cirujano + anestesia + ayudantía, el bloque debe salir completo.
        3. NO inventar valor nuevo: todo componente debe salir de
           - líneas ya presentes en el reacondicionado, o
           - reconstrucción porcentual exacta soportada por tarifa SQL.
        4. Si no se puede cerrar el bloque completo con consistencia, NO marcar SUBSANADO_FIRME.
        """
        padre = decision.padre_soat.strip()
        honor = decision.honorario_cirujano.strip()
        grupo = decision.grupo_quirurgico.strip().zfill(2)
        pct = int(decision.porcentaje or 100)

        datos_h = self.obtener_datos_honorario(padre) or {}
        tarifa = self.obtener_tarifa(honor, anio) if honor else None
        codigos_grupo = self.obtener_codigos_grupo(grupo) if grupo else set()

        lineas_factura = [r for r in filas_reac if _get(r, IDX_FACTURA).strip() == factura]

        # 1) Tomar candidato valorizado principal del padre o de procedimientos del mismo grupo
        base_candidates = self._collect_base_candidates(lineas_factura, padre, codigos_grupo)
        if not base_candidates:
            return BlockRearmResult(
                estado="NO_SUBSANABLE_AUTOMATICO",
                motivo="No existe una línea valorizada base para rearmar el bloque desde el reacondicionado.",
                reglas=["SIN_BASE_VALORIZADA_REAC"],
            )

        # Elegir la línea base de mayor valor del padre / mismo grupo
        base_line = sorted(base_candidates, key=lambda r: _to_int(_get(r, IDX_VTR)), reverse=True)[0]
        valor_base = _to_int(_get(base_line, IDX_VTR))
        desc_padre = str(datos_h.get("descripcion") or _get(base_line, IDX_DESCRIPCION) or f"PROCEDIMIENTO {padre}")

        # 2) Determinar componente cirujano exacto
        comp_cir = self._make_cirujano_component(
            padre=padre,
            honorario=honor,
            grupo=grupo,
            valor_base=valor_base,
            tarifa=tarifa,
            pct=pct,
        )

        # 3) Determinar si el físico / DB exigen componentes adicionales
        #    En 2108 procedimientos real, si el bloque existe con anestesia/ayudantía en físico,
        #    no basta con padre + cirujano.
        components = [comp_cir]

        ane = self._infer_component_from_tariff("anestesia", padre, grupo, pct, tarifa)
        ayu = self._infer_component_from_tariff("ayudantia", padre, grupo, pct, tarifa)
        sala = self._infer_component_from_tariff("sala", padre, grupo, pct, tarifa)

        # Regla conservadora: incluir solo componentes con valor > 0
        for c in (ane, ayu, sala):
            if c and c.amount > 0:
                components.append(c)

        # 4) Validar que el bloque no quede “vacío” de componentes cuando el caso exige más que cirujano
        #    Si el grupo/padre/honorario sugieren un bloque con ane/ayu y no salió nada, se deja en revisión.
        if tarifa and pct in (50, 75, 100):
            expected_extra = self._expected_extra_roles(tarifa, pct)
            got_extra = {c.role for c in components if c.role != "cirujano"}
            if expected_extra - got_extra:
                return BlockRearmResult(
                    estado="REQUIERE_REVISION",
                    motivo=f"El bloque exige más componentes ({sorted(expected_extra)}) y no todos pudieron reconstruirse desde el reacondicionado / tarifa.",
                    reglas=["BLOQUE_INCOMPLETO_NO_FIRME"],
                )

        # 5) Armar filas FURIPS2 del bloque completo
        new_rows = self._render_block_rows(
            factura=factura,
            padre=padre,
            desc_padre=desc_padre,
            components=components,
            lineas_factura=lineas_factura,
        )

        return BlockRearmResult(
            estado="SUBSANADO_FIRME",
            motivo="Bloque quirúrgico completo rearmado desde el reacondicionado con padre, cirujano y componentes consistentes por grupo/tarifa.",
            block_rows=new_rows,
            reglas=["REARMAR_BLOQUE_COMPLETO_DESDE_REAC", "USAR_TARIFA_SQL", "USAR_RENOMBRES"],
        )

    # ---- helpers ----

    def _collect_base_candidates(self, lineas_factura: List[List[str]], padre: str, codigos_grupo: set) -> List[List[str]]:
        out = []
        for r in lineas_factura:
            cod = _get(r, IDX_CODIGO).strip()
            val = _to_int(_get(r, IDX_VTR))
            if val <= 0:
                continue
            if cod == padre or cod in codigos_grupo:
                out.append(r)
        return out

    def _make_cirujano_component(
        self,
        padre: str,
        honorario: str,
        grupo: str,
        valor_base: int,
        tarifa: Optional[Dict[str, Any]],
        pct: int,
    ) -> BlockComponent:
        # Si la tarifa existe, el cirujano sale por porcentaje exacto del especialista
        amount = valor_base
        if tarifa:
            amount = self._valor_por_prefijo("especialista", tarifa, pct) or valor_base

        return BlockComponent(
            role="cirujano",
            code=honorario,
            description=f"{padre} HONORARIOS CIRUJANO GRUPO {grupo}",
            amount=amount,
        )

    def _infer_component_from_tariff(
        self,
        kind: str,   # anestesia | ayudantia | sala
        padre: str,
        grupo: str,
        pct: int,
        tarifa: Optional[Dict[str, Any]],
    ) -> Optional[BlockComponent]:
        if not tarifa:
            return None

        prefix_map = {
            "anestesia": ("anestesiologia", "39109", f"{padre} HONORARIOS DEL ANESTESIOLOGO PROFESIONAL"),
            "ayudantia": ("ayudantia", "39122", f"{padre} HONORARIOS DEL AYUDANTE PROFESIONAL"),
            "sala": ("derechos_sala", "39213", f"{padre} DERECHOS DE SALA GRUPO {grupo}"),
        }
        prefijo, default_code, desc = prefix_map[kind]
        amount = self._valor_por_prefijo(prefijo, tarifa, pct)
        if amount <= 0:
            return None

        return BlockComponent(
            role=kind,
            code=default_code,
            description=desc,
            amount=amount,
        )

    def _valor_por_prefijo(self, prefijo: str, tarifa: Dict[str, Any], pct: int) -> int:
        key = f"{prefijo}_{pct}"
        try:
            return int(float(str(tarifa.get(key, 0) or 0).replace(",", ".")))
        except Exception:
            return 0

    def _expected_extra_roles(self, tarifa: Dict[str, Any], pct: int) -> set:
        out = set()
        checks = {
            "anestesia": f"anestesiologia_{pct}",
            "ayudantia": f"ayudantia_{pct}",
            "sala": f"derechos_sala_{pct}",
        }
        for role, key in checks.items():
            try:
                if int(float(str(tarifa.get(key, 0) or 0).replace(",", "."))) > 0:
                    out.add(role)
            except Exception:
                pass
        return out

    def _render_block_rows(
        self,
        factura: str,
        padre: str,
        desc_padre: str,
        components: List[BlockComponent],
        lineas_factura: List[List[str]],
    ) -> List[List[str]]:
        max_consec = 0
        for r in lineas_factura:
            try:
                max_consec = max(max_consec, int(float(_get(r, IDX_CONSEC) or 0)))
            except Exception:
                pass
        consec = max_consec + 1

        rows: List[List[str]] = []

        # Padre en cero
        rows.append([
            factura, str(consec), "2", padre, desc_padre[:100], "0", "0", "0", "0"
        ])
        consec += 1

        # Componentes en orden ADRES lógico
        role_order = {"cirujano": 1, "anestesia": 2, "ayudantia": 3, "sala": 4, "materiales": 5}
        for comp in sorted(components, key=lambda c: role_order.get(c.role, 99)):
            rows.append([
                factura,
                str(consec),
                "2",
                comp.code,
                comp.description[:100],
                "1",
                str(comp.amount),
                str(comp.amount),
                str(comp.amount),
            ])
            consec += 1

        return rows
