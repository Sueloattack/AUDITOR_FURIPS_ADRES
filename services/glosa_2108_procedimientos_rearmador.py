from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from schemas import furips2_schema as f2
from services.parser import get_campo


ROLE_SQL_MAP = {
    "esp": "cirujano",
    "ane": "anestesia",
    "ayu": "ayudantia",
    "sal": "sala",
    "mat": "materiales",
}
ROLE_PREFIJO_MAP = {
    "cirujano": "especialista",
    "anestesia": "anestesiologia",
    "ayudantia": "ayudantia",
    "sala": "derechos_sala",
    "materiales": "materiales",
}
ROLE_DESC_MAP = {
    "cirujano": f2.FORMATO_DESC_CIRUJANO,
    "anestesia": f2.FORMATO_DESC_ANESTESIA,
    "ayudantia": f2.FORMATO_DESC_AYUDANTIA,
    "sala": f2.FORMATO_DESC_SALA,
    "materiales": f2.FORMATO_DESC_MATERIALES,
}
ROLE_ORDER = {
    "cirujano": 1,
    "anestesia": 2,
    "ayudantia": 3,
    "sala": 4,
    "materiales": 5,
}
ROLE_CODE_KEYS = {
    "cirujano": "codigo_honorario",
    "anestesia": "codigo_anestesia",
    "ayudantia": "codigo_ayudantia",
    "sala": "codigo_sala",
    "materiales": "codigo_materiales",
}


@dataclass
class Decision2108Procedimiento:
    factura: str
    padre_soat: str
    honorario_cirujano: str
    grupo_quirurgico: str
    porcentaje: int
    fuente_padre: str = ""
    fuente_honorario: str = ""
    confidence: str = "baja"
    codigo_elemento_excel: str = ""
    roles_observados: Set[str] = field(default_factory=set)
    codigos_observados: Dict[str, str] = field(default_factory=dict)


@dataclass
class CandidateLine:
    idx: int
    codigo: str
    descripcion: str
    valor: int
    role_sql: str
    pct_sql: int
    group_matches: Set[str] = field(default_factory=set)
    source_row: List[str] = field(default_factory=list)


@dataclass
class ClusterLine:
    idx: int
    role: str
    codigo: str
    descripcion: str
    valor: int
    source_row: List[str] = field(default_factory=list)
    score: int = 0


@dataclass
class BlockCluster:
    parent_code: str
    lines: List[ClusterLine] = field(default_factory=list)
    cleanup_ids: List[int] = field(default_factory=list)

    @property
    def line_ids(self) -> List[int]:
        return sorted({line.idx for line in self.lines} | set(self.cleanup_ids))

    def roles_presentes(self) -> Set[str]:
        return {line.role for line in self.lines}

    def total_valor(self) -> int:
        return sum(line.valor for line in self.lines)


@dataclass
class BlockComponent:
    role: str
    code: str
    description: str
    amount: int


@dataclass
class BlockRearmResult:
    estado: str
    motivo: str
    block_rows: List[List[str]] = field(default_factory=list)
    reglas: List[str] = field(default_factory=list)
    indices_a_reemplazar: List[int] = field(default_factory=list)
    roles_encontrados: Set[str] = field(default_factory=set)


class Rearmador2108Procedimientos:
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

    def clasificar_lineas_factura(
        self,
        lineas_factura_indexadas: Sequence[Tuple[int, List[str]]],
        resolved_blocks: Sequence[Any],
        anio: str,
    ) -> List[CandidateLine]:
        tarifas: Dict[str, Dict[str, Any]] = {}
        grupos: Dict[str, Set[str]] = {}
        anchor_codes: Set[str] = set()
        for block in resolved_blocks:
            honorario = str(getattr(block, "honorario_cirujano", "") or "").strip()
            grupo = str(getattr(block, "grupo", "") or "").strip()
            anchor_codes.add(str(getattr(block, "parent_code", "") or "").strip())
            anchor_codes.add(honorario)
            anchor_codes.update(
                str(codigo or "").strip()
                for codigo in dict(getattr(block, "codigos_observados", {}) or {}).values()
                if str(codigo or "").strip()
            )
            decision = getattr(block, "decision", None)
            if decision is not None:
                anchor_codes.add(str(getattr(decision, "codigo_reemplazar_final", "") or "").strip())
                anchor_codes.add(str(getattr(decision, "codigo_soat_final", "") or "").strip())
                anchor_codes.add(str(getattr(decision, "codigo_honorario_final", "") or "").strip())
            if honorario and honorario not in tarifas:
                tarifas[honorario] = dict(self.obtener_tarifa(honorario, anio) or {})
            if grupo and grupo not in grupos:
                grupos[grupo] = set(self.obtener_codigos_grupo(grupo) or set())

        candidatos: List[CandidateLine] = []
        for idx, fila in lineas_factura_indexadas:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            descripcion = get_campo(fila, f2.IDX_DESCRIPCION).strip()
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor <= 0:
                continue
            role_sql = self._role_sql_for_code(codigo)
            pct_sql = 0
            if role_sql:
                prefijo = ROLE_PREFIJO_MAP.get(role_sql, "especialista")
                pct_sql = self._best_pct_for_value(valor, tarifas.values(), prefijo)
            group_matches = {grupo for grupo, codigos in grupos.items() if codigo in codigos}
            if not role_sql and not group_matches and codigo not in anchor_codes:
                continue
            candidatos.append(
                CandidateLine(
                    idx=idx,
                    codigo=codigo,
                    descripcion=descripcion,
                    valor=valor,
                    role_sql=role_sql,
                    pct_sql=pct_sql,
                    group_matches=group_matches,
                    source_row=list(fila),
                )
            )
        return candidatos

    def construir_cluster_para_bloque(
        self,
        resolved_block: Any,
        candidate_lines: Sequence[CandidateLine],
        used_line_ids: Set[int],
        anio: str,
        protected_codes: Optional[Set[str]] = None,
    ) -> Optional[BlockCluster]:
        roles_esperados = set(getattr(resolved_block, "valores_esperados", {}) or getattr(resolved_block, "roles_observados", set()) or {"cirujano"})
        if not roles_esperados:
            roles_esperados = {"cirujano"}
        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        honorario = str(getattr(resolved_block, "honorario_cirujano", "") or "").strip()
        grupo = str(getattr(resolved_block, "grupo", "") or "").strip()
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})
        tarifa = self.obtener_tarifa(honorario, anio) if honorario else None

        anchor_indices = [line.idx for line in candidate_lines if line.codigo in {parent_code, honorario, *codigos_observados.values()}]
        cluster_lines: List[ClusterLine] = []
        cluster_incompleto = False

        for role in sorted(roles_esperados, key=lambda item: ROLE_ORDER.get(item, 99)):
            mejor: Optional[ClusterLine] = None
            for candidate in candidate_lines:
                if candidate.idx in used_line_ids:
                    continue
                candidate_role = self._resolve_role_for_block(candidate, resolved_block, tarifa)
                if candidate_role != role:
                    continue
                score = self._score_candidate_for_role(candidate, role, resolved_block, tarifa, anchor_indices)
                if score < 25:
                    continue
                if mejor is None or score > mejor.score or (score == mejor.score and candidate.valor > mejor.valor):
                    mejor = ClusterLine(
                        idx=candidate.idx,
                        role=role,
                        codigo=candidate.codigo,
                        descripcion=candidate.descripcion,
                        valor=candidate.valor,
                        source_row=list(candidate.source_row),
                        score=score,
                    )
            if mejor is None:
                mejor = self._find_direct_candidate_for_role(
                    role,
                    resolved_block,
                    candidate_lines,
                    used_line_ids,
                    anchor_indices,
                )
            if mejor is None:
                cluster_incompleto = True
                break
            cluster_lines.append(mejor)
            anchor_indices.append(mejor.idx)

        if cluster_incompleto:
            cluster_lines = self._build_visible_cluster_fallback(
                resolved_block,
                candidate_lines,
                used_line_ids,
                sorted(roles_esperados, key=lambda item: ROLE_ORDER.get(item, 99)),
            )
            if not cluster_lines:
                return None

        cluster_lines.sort(key=lambda item: item.idx)
        cleanup_ids = self._cleanup_candidate_indices(
            cluster_lines,
            candidate_lines,
            resolved_block,
            protected_codes=protected_codes,
        )
        return BlockCluster(parent_code=parent_code, lines=cluster_lines, cleanup_ids=cleanup_ids)

    def rearmar_bloque_desde_cluster(
        self,
        resolved_block: Any,
        cluster: BlockCluster,
        lineas_factura: Sequence[List[str]],
    ) -> BlockRearmResult:
        if not cluster.lines:
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No se encontraron líneas reales del reacondicionado para el bloque 2108.",
                reglas=["SIN_CLUSTER_REAC"],
            )

        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        grupo = int(str(getattr(resolved_block, "grupo", "0") or "0").strip() or 0)
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})
        datos_honorario = dict(self.obtener_datos_honorario(parent_code) or {})
        desc_padre = str(
            datos_honorario.get("nombre_procedimiento")
            or datos_honorario.get("descripcion")
            or self._parent_description(cluster.lines)
            or f"PROCEDIMIENTO {parent_code}"
        )

        max_consec = 0
        for fila in lineas_factura:
            try:
                max_consec = max(max_consec, int(float(get_campo(fila, f2.IDX_CONSECUTIVO) or 0)))
            except Exception:
                pass
        consec = max_consec + 1

        rows: List[List[str]] = [
            [parent_code and cluster.lines[0].source_row[f2.IDX_FACTURA] or "", str(consec), "2", parent_code, desc_padre[:100], "0", "0", "0", "0"]
        ]
        consec += 1

        componentes: List[BlockComponent] = []
        for line in sorted(cluster.lines, key=lambda item: ROLE_ORDER.get(item.role, 99)):
            component_code = (
                str(codigos_observados.get(line.role) or "").strip()
                or str(datos_honorario.get(ROLE_CODE_KEYS.get(line.role, "")) or "").strip()
                or (str(getattr(resolved_block, "honorario_cirujano", "") or "").strip() if line.role == "cirujano" else "")
                or line.codigo
            )
            renombre = self.buscar_renombre(component_code) if component_code else None
            if renombre and str(renombre.get("nombre_completo") or "").strip():
                descripcion_base = str(renombre.get("nombre_completo") or "").strip()
            else:
                formato = ROLE_DESC_MAP.get(line.role, f2.FORMATO_DESC_CIRUJANO)
                descripcion_base = f2.formatear_descripcion(formato, parent_code, grupo or 0)
            descripcion = self._prefix_parent_code(parent_code, descripcion_base)
            componentes.append(
                BlockComponent(
                    role=line.role,
                    code=component_code,
                    description=descripcion,
                    amount=line.valor,
                )
            )

        for component in sorted(componentes, key=lambda item: ROLE_ORDER.get(item.role, 99)):
            rows.append([
                cluster.lines[0].source_row[f2.IDX_FACTURA],
                str(consec),
                "2",
                component.code,
                component.description[:100],
                "1",
                str(component.amount),
                str(component.amount),
                str(component.amount),
            ])
            consec += 1

        return BlockRearmResult(
            estado="SUBSANADO_FIRME",
            motivo="Bloque quirúrgico rearmado desde líneas reales del reacondicionado, preservando roles visibles y economía base.",
            block_rows=rows,
            reglas=["REARMAR_BLOQUE_COMPLETO_DESDE_CLUSTER", "PRESERVAR_VALORES_REALES_REAC"],
            indices_a_reemplazar=cluster.line_ids,
            roles_encontrados=cluster.roles_presentes(),
        )

    def rearmar_bloque_visible_escalado(
        self,
        resolved_block: Any,
        lineas_factura_indexadas: Sequence[Tuple[int, List[str]]],
        lineas_factura: Sequence[List[str]],
    ) -> BlockRearmResult:
        roles_ordenados = sorted(
            set(getattr(resolved_block, "valores_esperados", {}) or getattr(resolved_block, "roles_observados", {}) or {"cirujano"}),
            key=lambda item: ROLE_ORDER.get(item, 99),
        )
        valores_visibles = {
            role: self._safe_int(valor)
            for role, valor in dict(getattr(resolved_block, "valores_esperados", {}) or {}).items()
            if self._safe_int(valor) > 0
        }
        if not valores_visibles or any(role not in valores_visibles for role in roles_ordenados):
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No hay valores visibles suficientes para escalar el bloque desde la evidencia original.",
                reglas=["SIN_VALORES_VISIBLES_ESCALABLES"],
            )

        base_line = self._select_scaled_base_line(resolved_block, lineas_factura_indexadas, roles_ordenados)
        if base_line is None:
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No se encontró una línea económica base en el reacondicionado para redistribuir el bloque visible.",
                reglas=["SIN_BASE_ECONOMICA_REAC"],
            )

        base_idx, base_row, base_total = base_line
        valores_escalados = self._scale_role_values_exact(valores_visibles, base_total, roles_ordenados)
        if not valores_escalados:
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No fue posible escalar los valores visibles sin romper la economía base del reacondicionado.",
                reglas=["ESCALADO_VISIBLE_INVALIDO"],
            )

        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        grupo = int(str(getattr(resolved_block, "grupo", "0") or "0").strip() or 0)
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})
        decision = getattr(resolved_block, "decision", None)
        datos_honorario = dict(getattr(decision, "datos_honorario", {}) or {}) if decision is not None else {}
        desc_padre = str(
            datos_honorario.get("nombre_procedimiento")
            or datos_honorario.get("descripcion")
            or get_campo(base_row, f2.IDX_DESCRIPCION)
            or f"PROCEDIMIENTO {parent_code}"
        )

        max_consec = 0
        for fila in lineas_factura:
            try:
                max_consec = max(max_consec, int(float(get_campo(fila, f2.IDX_CONSECUTIVO) or 0)))
            except Exception:
                pass
        consec = max_consec + 1

        factura = get_campo(base_row, f2.IDX_FACTURA)
        rows: List[List[str]] = [
            [factura, str(consec), "2", parent_code, desc_padre[:100], "0", "0", "0", "0"]
        ]
        consec += 1

        for role in roles_ordenados:
            component_code = (
                str(codigos_observados.get(role) or "").strip()
                or str(datos_honorario.get(ROLE_CODE_KEYS.get(role, "")) or "").strip()
                or (str(getattr(resolved_block, "honorario_cirujano", "") or "").strip() if role == "cirujano" else "")
            )
            if not component_code:
                return BlockRearmResult(
                    estado="REQUIERE_REVISION",
                    motivo=f"No hay código visible o normativo para el rol {role} en el bloque escalado.",
                    reglas=["SIN_CODIGO_ROL_ESCALADO"],
                )
            renombre = self.buscar_renombre(component_code) if component_code else None
            if renombre and str(renombre.get("nombre_completo") or "").strip():
                descripcion_base = str(renombre.get("nombre_completo") or "").strip()
            else:
                formato = ROLE_DESC_MAP.get(role, f2.FORMATO_DESC_CIRUJANO)
                descripcion_base = f2.formatear_descripcion(formato, parent_code, grupo or 0)
            descripcion = self._prefix_parent_code(parent_code, descripcion_base)
            monto = valores_escalados.get(role, 0)
            rows.append([
                factura,
                str(consec),
                "2",
                component_code,
                descripcion[:100],
                "1",
                str(monto),
                str(monto),
                str(monto),
            ])
            consec += 1

        return BlockRearmResult(
            estado="SUBSANADO_FIRME",
            motivo="Bloque visible rearmado desde evidencia original, escalado exactamente al total base del reacondicionado.",
            block_rows=rows,
            reglas=["REARMAR_BLOQUE_VISIBLE_ESCALADO", "ESCALADO_VISIBLE_ORIGINAL", "PRESERVAR_TOTAL_REAC"],
            indices_a_reemplazar=[base_idx],
            roles_encontrados=set(roles_ordenados),
        )

    def rearmar_desde_reacondicionado(
        self,
        factura: str,
        filas_reac: List[List[str]],
        decision: Decision2108Procedimiento,
        anio: str,
    ) -> BlockRearmResult:
        padre = str(decision.padre_soat or "").strip()
        honorario = str(decision.honorario_cirujano or "").strip()
        grupo = str(decision.grupo_quirurgico or "").strip().zfill(2)

        if not padre or not honorario:
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No hay padre y honorario suficientes para rearmar el bloque 2108 sobre el reacondicionado.",
                reglas=["SIN_PADRE_O_HONORARIO"],
            )

        lineas_factura_indexadas = [
            (idx, fila)
            for idx, fila in enumerate(filas_reac)
            if get_campo(fila, f2.IDX_FACTURA) == factura
        ]
        visible_roles = set(decision.roles_observados or self._roles_visibles_en_lineas(lineas_factura_indexadas, padre, honorario, grupo))
        visible_roles.add("cirujano")

        resolved_block = type(
            "ResolvedBlockCompat",
            (),
            {
                "parent_code": padre,
                "honorario_cirujano": honorario,
                "grupo": grupo,
                "roles_observados": visible_roles,
                "codigos_observados": dict(decision.codigos_observados or {"cirujano": honorario}),
            },
        )()
        candidatos = self.clasificar_lineas_factura(lineas_factura_indexadas, [resolved_block], anio)
        cluster = self.construir_cluster_para_bloque(resolved_block, candidatos, set(), anio)
        if not cluster:
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="No fue posible construir un cluster firme desde líneas reales del reacondicionado.",
                reglas=["SIN_CLUSTER_REAC"],
            )
        if visible_roles - cluster.roles_presentes():
            return BlockRearmResult(
                estado="REQUIERE_REVISION",
                motivo="El reacondicionado no contiene todos los roles reales visibles del bloque.",
                reglas=["BLOQUE_INCOMPLETO_NO_FIRME"],
                indices_a_reemplazar=cluster.line_ids,
                roles_encontrados=cluster.roles_presentes(),
            )
        return self.rearmar_bloque_desde_cluster(resolved_block, cluster, [fila for _, fila in lineas_factura_indexadas])

    def _roles_visibles_en_lineas(
        self,
        lineas_factura_indexadas: Sequence[Tuple[int, List[str]]],
        padre: str,
        honorario: str,
        grupo: str,
    ) -> Set[str]:
        roles = {"cirujano"}
        codigos_grupo = set(self.obtener_codigos_grupo(grupo) or set()) if grupo else set()
        for _, fila in lineas_factura_indexadas:
            codigo = get_campo(fila, f2.IDX_CODIGO).strip()
            valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
            if valor <= 0:
                continue
            if codigo in {padre, honorario}:
                roles.add("cirujano")
                continue
            role_sql = self._role_sql_for_code(codigo)
            if role_sql and (not codigos_grupo or codigo in codigos_grupo):
                roles.add(role_sql)
        return roles

    def _resolve_role_for_block(
        self,
        candidate: CandidateLine,
        resolved_block: Any,
        tarifa: Optional[Dict[str, Any]],
    ) -> str:
        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        honorario = str(getattr(resolved_block, "honorario_cirujano", "") or "").strip()
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})
        decision = getattr(resolved_block, "decision", None)
        datos_honorario = dict(getattr(decision, "datos_honorario", {}) or {}) if decision is not None else {}

        for role, codigo in codigos_observados.items():
            if str(codigo or "").strip() == candidate.codigo:
                return role
        for role, key in ROLE_CODE_KEYS.items():
            codigo_normativo = str(datos_honorario.get(key) or "").strip()
            if codigo_normativo and codigo_normativo == candidate.codigo:
                return role
        if candidate.codigo == honorario or candidate.codigo == parent_code:
            return "cirujano"
        if candidate.role_sql:
            return candidate.role_sql
        if tarifa:
            for role, prefijo in ROLE_PREFIJO_MAP.items():
                pct, _ = self.detectar_porcentaje(candidate.valor, tarifa, prefijo=prefijo)
                if pct in {50, 75, 100}:
                    return role
        return ""

    def _score_candidate_for_role(
        self,
        candidate: CandidateLine,
        role: str,
        resolved_block: Any,
        tarifa: Optional[Dict[str, Any]],
        anchor_indices: Sequence[int],
    ) -> int:
        score = 0
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})
        decision = getattr(resolved_block, "decision", None)
        datos_honorario = dict(getattr(decision, "datos_honorario", {}) or {}) if decision is not None else {}
        grupo = str(getattr(resolved_block, "grupo", "") or "").strip()
        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        honorario = str(getattr(resolved_block, "honorario_cirujano", "") or "").strip()
        valor_esperado = self._safe_int(dict(getattr(resolved_block, "valores_esperados", {}) or {}).get(role, 0))

        if str(codigos_observados.get(role) or "").strip() == candidate.codigo:
            score += 100
        codigo_normativo = str(datos_honorario.get(ROLE_CODE_KEYS.get(role, "")) or "").strip()
        if codigo_normativo and codigo_normativo == candidate.codigo:
            score += 85
        if role == "cirujano" and candidate.codigo in {honorario, parent_code}:
            score += 90
        if candidate.role_sql == role:
            score += 60
        if valor_esperado > 0:
            if self._value_matches_expected(candidate.valor, valor_esperado):
                score += 130
            elif abs(candidate.valor - valor_esperado) <= max(2000, int(valor_esperado * 0.12)):
                score += 35
            else:
                score -= 45
        if tarifa:
            prefijo = ROLE_PREFIJO_MAP.get(role, "especialista")
            pct, _ = self.detectar_porcentaje(candidate.valor, tarifa, prefijo=prefijo)
            if pct in {50, 75, 100}:
                score += 40
        if grupo and grupo in candidate.group_matches:
            score += 25
        if grupo and candidate.group_matches and grupo not in candidate.group_matches:
            score -= 120
        if anchor_indices:
            distance = min(abs(candidate.idx - anchor) for anchor in anchor_indices)
            if distance <= 2:
                score += 10
            elif distance <= 5:
                score += 5
        if candidate.role_sql and candidate.role_sql != role and role != "cirujano":
            score -= 80
        return score

    def _cleanup_candidate_indices(
        self,
        cluster_lines: Sequence[ClusterLine],
        candidate_lines: Sequence[CandidateLine],
        resolved_block: Any,
        protected_codes: Optional[Set[str]] = None,
    ) -> List[int]:
        if not cluster_lines:
            return []
        selected_ids = {line.idx for line in cluster_lines}
        min_idx = min(selected_ids)
        max_idx = max(selected_ids)
        protected_codes = {str(code or "").strip() for code in (protected_codes or set()) if str(code or "").strip()}
        cleanup: List[int] = []
        for candidate in candidate_lines:
            if candidate.idx in selected_ids:
                continue
            if candidate.idx < (min_idx - 1) or candidate.idx > (max_idx + 1):
                continue
            if candidate.codigo in protected_codes:
                continue
            if not candidate.role_sql and not candidate.codigo.startswith("39"):
                continue
            role = self._resolve_role_for_block(candidate, resolved_block, None)
            valor_esperado = self._safe_int(dict(getattr(resolved_block, "valores_esperados", {}) or {}).get(role, 0)) if role else 0
            if valor_esperado and self._value_matches_expected(candidate.valor, valor_esperado):
                continue
            cleanup.append(candidate.idx)
        return sorted(set(cleanup))

    def _build_visible_cluster_fallback(
        self,
        resolved_block: Any,
        candidate_lines: Sequence[CandidateLine],
        used_line_ids: Set[int],
        roles_ordenados: Sequence[str],
    ) -> Optional[List[ClusterLine]]:
        codigos_objetivo_por_rol = {
            role: self._candidate_codes_for_role(resolved_block, role)
            for role in roles_ordenados
        }
        relevantes: List[CandidateLine] = []
        for candidate in candidate_lines:
            if candidate.idx in used_line_ids:
                continue
            candidate_role = self._resolve_role_for_block(candidate, resolved_block, None)
            if candidate_role in roles_ordenados or any(candidate.codigo in codigos for codigos in codigos_objetivo_por_rol.values()):
                relevantes.append(candidate)
        if not relevantes:
            return None

        ventanas = self._split_candidate_windows(relevantes)
        ventanas.sort(
            key=lambda window: (
                -sum(1 for candidate in window if any(candidate.codigo in codigos for codigos in codigos_objetivo_por_rol.values())),
                (window[-1].idx - window[0].idx) if window else 0,
                window[0].idx if window else 0,
            )
        )

        for ventana in ventanas:
            usados_locales: Set[int] = set()
            anchor_indices = [
                candidate.idx
                for candidate in ventana
                if any(candidate.codigo in codigos for codigos in codigos_objetivo_por_rol.values())
            ]
            cluster_lines: List[ClusterLine] = []
            for role in roles_ordenados:
                mejor = self._pick_visible_candidate_for_role(
                    role,
                    resolved_block,
                    ventana,
                    usados_locales,
                    anchor_indices,
                    codigos_objetivo_por_rol.get(role, set()),
                )
                if mejor is None:
                    cluster_lines = []
                    break
                cluster_lines.append(mejor)
                usados_locales.add(mejor.idx)
                anchor_indices.append(mejor.idx)
            if cluster_lines:
                return cluster_lines
        return None

    def _split_candidate_windows(
        self,
        candidates: Sequence[CandidateLine],
        max_gap: int = 4,
    ) -> List[List[CandidateLine]]:
        candidatos_ordenados = sorted(candidates, key=lambda item: item.idx)
        if not candidatos_ordenados:
            return []

        ventanas: List[List[CandidateLine]] = [[candidatos_ordenados[0]]]
        for candidate in candidatos_ordenados[1:]:
            if candidate.idx - ventanas[-1][-1].idx <= max_gap:
                ventanas[-1].append(candidate)
            else:
                ventanas.append([candidate])
        return ventanas

    def _pick_visible_candidate_for_role(
        self,
        role: str,
        resolved_block: Any,
        window: Sequence[CandidateLine],
        used_local_ids: Set[int],
        anchor_indices: Sequence[int],
        target_codes: Set[str],
    ) -> Optional[ClusterLine]:
        valor_esperado = self._safe_int(dict(getattr(resolved_block, "valores_esperados", {}) or {}).get(role, 0))
        honorario = str(getattr(resolved_block, "honorario_cirujano", "") or "").strip()
        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()

        mejor: Optional[ClusterLine] = None
        mejor_score = -10**9
        for candidate in window:
            if candidate.idx in used_local_ids:
                continue
            candidate_role = self._resolve_role_for_block(candidate, resolved_block, None)
            exact_code = candidate.codigo in target_codes
            compatible_role = candidate_role == role or (role == "cirujano" and candidate.codigo in {honorario, parent_code})
            if not exact_code and not compatible_role:
                continue

            score = 0
            if exact_code:
                score += 250
            if compatible_role:
                score += 120
            if candidate.role_sql == role:
                score += 40
            if valor_esperado > 0:
                if self._value_matches_expected(candidate.valor, valor_esperado):
                    score += 100
                elif abs(candidate.valor - valor_esperado) <= max(2000, int(valor_esperado * 0.12)):
                    score += 25
                else:
                    score -= 35
            if anchor_indices:
                score -= min(abs(candidate.idx - anchor) for anchor in anchor_indices)
            if exact_code and candidate_role == role:
                score += 25
            if candidate_role and candidate_role != role and not exact_code:
                score -= 200

            if score > mejor_score:
                mejor_score = score
                mejor = ClusterLine(
                    idx=candidate.idx,
                    role=role,
                    codigo=candidate.codigo,
                    descripcion=candidate.descripcion,
                    valor=candidate.valor,
                    source_row=list(candidate.source_row),
                    score=score,
                )
        return mejor

    def _select_scaled_base_line(
        self,
        resolved_block: Any,
        lineas_factura_indexadas: Sequence[Tuple[int, List[str]]],
        roles_ordenados: Sequence[str],
    ) -> Optional[Tuple[int, List[str], int]]:
        parent_code = str(getattr(resolved_block, "parent_code", "") or "").strip()
        honorario = str(getattr(resolved_block, "honorario_cirujano", "") or "").strip()
        codigos_observados = dict(getattr(resolved_block, "codigos_observados", {}) or {})

        prioridades: List[str] = [parent_code, honorario]
        prioridades.extend(str(codigos_observados.get(role) or "").strip() for role in roles_ordenados)
        vistos: Set[str] = set()
        for codigo in prioridades:
            codigo_norm = str(codigo or "").strip()
            if not codigo_norm or codigo_norm in vistos:
                continue
            vistos.add(codigo_norm)
            matches: List[Tuple[int, List[str], int]] = []
            for idx, fila in lineas_factura_indexadas:
                if get_campo(fila, f2.IDX_CODIGO).strip() != codigo_norm:
                    continue
                valor = self._safe_int(get_campo(fila, f2.IDX_VLR_RECLAM)) or self._safe_int(get_campo(fila, f2.IDX_VLR_TOTAL))
                if valor <= 0:
                    continue
                matches.append((idx, list(fila), valor))
            if matches:
                matches.sort(key=lambda item: (-item[2], item[0]))
                return matches[0]
        return None

    def _scale_role_values_exact(
        self,
        valores_base: Dict[str, int],
        total_objetivo: int,
        roles_ordenados: Sequence[str],
    ) -> Dict[str, int]:
        if total_objetivo <= 0 or not roles_ordenados or total_objetivo < len(roles_ordenados):
            return {}

        total_base = sum(max(0, self._safe_int(valores_base.get(role, 0))) for role in roles_ordenados)
        if total_base <= 0:
            return {}

        distribucion: Dict[str, int] = {role: 1 for role in roles_ordenados}
        remanente = total_objetivo - len(roles_ordenados)
        asignado = len(roles_ordenados)
        residuos: List[Tuple[float, str]] = []

        for role in roles_ordenados:
            base = max(0, self._safe_int(valores_base.get(role, 0)))
            if base <= 0:
                return {}
            crudo = (remanente * base) / total_base if remanente > 0 else 0
            extra = int(crudo)
            distribucion[role] += extra
            asignado += extra
            residuos.append((crudo - extra, role))

        faltante = total_objetivo - asignado
        for _, role in sorted(residuos, key=lambda item: (-item[0], ROLE_ORDER.get(item[1], 99))):
            if faltante <= 0:
                break
            distribucion[role] += 1
            faltante -= 1

        if faltante != 0 or sum(distribucion.values()) != total_objetivo:
            return {}
        return distribucion

    def _find_direct_candidate_for_role(
        self,
        role: str,
        resolved_block: Any,
        candidate_lines: Sequence[CandidateLine],
        used_line_ids: Set[int],
        anchor_indices: Sequence[int],
    ) -> Optional[ClusterLine]:
        codigos_objetivo = self._candidate_codes_for_role(resolved_block, role)
        if not codigos_objetivo:
            return None

        valor_esperado = self._safe_int(dict(getattr(resolved_block, "valores_esperados", {}) or {}).get(role, 0))
        mejor: Optional[ClusterLine] = None
        mejor_score = -10**9
        for candidate in candidate_lines:
            if candidate.idx in used_line_ids or candidate.codigo not in codigos_objetivo:
                continue
            score = 0
            if valor_esperado > 0:
                if self._value_matches_expected(candidate.valor, valor_esperado):
                    score += 100
                else:
                    score -= abs(candidate.valor - valor_esperado)
            if anchor_indices:
                score -= min(abs(candidate.idx - anchor) for anchor in anchor_indices)
            if score > mejor_score:
                mejor_score = score
                mejor = ClusterLine(
                    idx=candidate.idx,
                    role=role,
                    codigo=candidate.codigo,
                    descripcion=candidate.descripcion,
                    valor=candidate.valor,
                    source_row=list(candidate.source_row),
                    score=score,
                )
        return mejor

    def _candidate_codes_for_role(self, resolved_block: Any, role: str) -> Set[str]:
        decision = getattr(resolved_block, "decision", None)
        datos_honorario = dict(getattr(decision, "datos_honorario", {}) or {}) if decision is not None else {}
        codigos = {
            str(dict(getattr(resolved_block, "codigos_observados", {}) or {}).get(role) or "").strip(),
            str(datos_honorario.get(ROLE_CODE_KEYS.get(role, "")) or "").strip(),
        }
        if role == "cirujano":
            codigos.add(str(getattr(resolved_block, "honorario_cirujano", "") or "").strip())
            codigos.add(str(getattr(resolved_block, "parent_code", "") or "").strip())
        return {codigo for codigo in codigos if codigo}

    def _prefix_parent_code(self, parent_code: str, descripcion: str) -> str:
        descripcion_norm = str(descripcion or "").strip()
        parent_norm = str(parent_code or "").strip()
        if not descripcion_norm or not parent_norm:
            return descripcion_norm[:100]
        if descripcion_norm.startswith(f"{parent_norm} "):
            return descripcion_norm[:100]
        return f"{parent_norm} {descripcion_norm}"[:100]

    def _value_matches_expected(self, valor: int, esperado: int) -> bool:
        if esperado <= 0:
            return valor == 0
        return abs(valor - esperado) / esperado <= 0.05

    def _role_sql_for_code(self, codigo: str) -> str:
        renombre = self.buscar_renombre(codigo)
        if not renombre:
            return ""
        return ROLE_SQL_MAP.get(str(renombre.get("tipo") or "").strip(), "")

    def _best_pct_for_value(
        self,
        valor: int,
        tarifas: Sequence[Dict[str, Any]],
        prefijo: str,
    ) -> int:
        for tarifa in tarifas:
            try:
                pct, _ = self.detectar_porcentaje(valor, tarifa, prefijo=prefijo)
            except Exception:
                pct = 0
            if pct in {50, 75, 100}:
                return pct
        return 0

    def _parent_description(self, lines: Sequence[ClusterLine]) -> str:
        for line in lines:
            if line.role == "cirujano":
                descripcion = str(line.descripcion or "").strip()
                if descripcion:
                    return descripcion
        return ""

    def _safe_int(self, value: Any) -> int:
        try:
            return int(float(str(value or 0)))
        except Exception:
            return 0
