
from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional, Dict, Tuple
import re, unicodedata, json, csv

IDX_FACTURA=0; IDX_CONSEC=1; IDX_TIPO=2; IDX_CODIGO=3; IDX_DESCRIPCION=4; IDX_CANTIDAD=5; IDX_VU=6; IDX_VTF=7; IDX_VTR=8

@dataclass
class GlosaInput:
    factura:str
    codigo_glosa:str
    descripcion_glosa:str
    tipo_elemento:str=""
    codigo_elemento:str=""
    descripcion_elemento:str=""
    valor_glosado:Optional[float]=None
    fila_excel:Optional[int]=None

@dataclass
class Decision:
    estado:str
    accion:str
    nuevo_tipo:Optional[str]
    matched_index:Optional[int]
    motivo:str
    confianza:str
    reglas:List[str]

def norm_text(s:object)->str:
    s="" if s is None else str(s).upper()
    s=unicodedata.normalize("NFKD", s).encode("ascii","ignore").decode("ascii")
    s=re.sub(r"[^A-Z0-9 ]+"," ",s)
    s=re.sub(r"\s+"," ",s).strip()
    return s

def get_row_total(row): 
    try:return float(row[IDX_VTR] or 0)
    except:return 0.0

def parse_furips_txt(path:str)->List[List[str]]:
    rows=[]
    with open(path,encoding='utf-8',errors='ignore') as f:
        for line in f:
            parts=line.rstrip("\n\r").split(",")
            if len(parts)<9: parts += [""]*(9-len(parts))
            rows.append(parts[:9])
    return rows

def write_furips_txt(rows,path):
    with open(path,'w',encoding='utf-8',newline='\n') as f:
        for row in rows:
            f.write(",".join(str(x) for x in row[:9])+"\n")

EXTERNAL_SUPPORT_PATTERNS=[r"ORDEN MEDICA",r"FORMULA MEDICA",r"EPICRISIS",r"HISTORIA CLINICA",r"EVOLUCION",r"NOTA OPERATORIA",r"PROTOCOLO OPERATORIO",r"REPORTE QUIRURGICO",r"STICKER",r"SERIAL",r"LOTE",r"INVIMA",r"REGISTRO SANITARIO",r"SOPORTE DE IMPLANTE",r"ETIQUETA DEL IMPLANTE",r"REMISION",r"RESULTADO DE PATOLOGIA"]
TYPE_SERVICE_PATTERNS=[r"TIPO DE SERVICIO",r"RELACIONADO COMO EL TIPO DE SERVICIO",r"INCONSISTENTE CON .* TIPO DE SERVICIO",r"REGISTRADO COMO EL TIPO DE SERVICIO"]

def requires_more_supports(glosa_text): 
    txt=norm_text(glosa_text)
    return any(re.search(p,txt) for p in EXTERNAL_SUPPORT_PATTERNS)

def is_type_service_issue(glosa_text):
    txt=norm_text(glosa_text)
    return any(re.search(p,txt) for p in TYPE_SERVICE_PATTERNS)

def has_any(text, patterns): return any(re.search(p,text) for p in patterns)

TYPE3_PATTERNS=[r"TRANSPORTE PRIMARIO", r"AMBULANCIA BASICA", r"TRASLADO PRIMARIO"]
TYPE4_PATTERNS=[r"INTERINSTITUCION", r"TRANSPORTE SECUNDARIO", r"TRASLADO DE AMBULANCIA", r"AMBULANCIA MEDICALIZADA"]
TYPE5_PATTERNS=[r"NUTRICION ENTERAL",r"NUTRICION PARENTERAL",r"FORMULA MAGISTRAL",r"FORMULA PEDIATRICA",r"BOLSA DE NUTRICION",r"SUPLEMENTO NUTRICIONAL",r"ALIMENTO PARA PROPOSITOS MEDICOS", r"\bPIVOT\b", r"NUTRICION"]
TYPE7_TRUE_PATTERNS=[r"OSTEOSINTESIS",r"\bTORNILLO\b",r"\bPLACA\b",r"\bCLAVO\b",r"\bPIN\b",r"KIRSCHNER",r"FIBERWIRE",r"\bANCLA\b",r"\bARANDELA\b",r"TUTOR EXTERNO",r"\bALAMBRE\b",r"CERCLAJE",r"FIJADOR",r"CANULAD",r"PROTESIS DE OSTEOSINTESIS",r"BASTONES? DE HOFFMAN"]
TYPE6_PATTERNS=[
    r"AQUACEL",r"APOSITO",r"VENDA",r"SONDA",r"CATETER",r"JERINGA",r"BRACE",r"MULETA",r"BASTON",
    r"MEDIA HOMBRE",r"MUNEQUERA",r"ORTESIS",r"FERULA",r"DRENAJE",r"BOLSA DE COLOSTOMIA",r"STENT",
    r"FILTRO",r"MALLA",r"GASA",r"COMPRESA",r"ESPUMA",r"HIDROFIBRA",r"YELCO",r"MACROGOTEO",
    r"LLAVE DE TRES VIAS",r"CONECTOR CLAVE",r"CANULA",r"CYSTOFLO",r"CUELLO RIGIDO",r"FILADELFIA",
    r"AMBU",r"TUBO ENDOTRAQUEAL",r"SUJETADOR DE TUBO",r"SONDA DE SUCCION",r"PELICULA TRANSPARENTE",
    r"AGUJA HIPODERMICA",r"EQUIPO BOMBA",r"EXTENSION DE ANESTESIA",r"TUBO TRAMPA",r"INCENTIVO RESPIRATORIO",
    r"MATRIZ OSEA DESMINERALIZADA", r"TROCAR", r"BALON CIFOPLASTIA", r"CEMENTO VERTEBROPLASTIA",
    r"KIT DE HERRAMIENTAS", r"CABESTRILLO", r"CAMINADOR", r"SISTEMA DE FIJAC", r"MENISCAL",
    r"SISTEMA DE GESTION DE FLUIDOS", r"SISTEMA DE GASTION DE FLUIDOS", r"SUPER SUTURA"
]
TYPE1_PATTERNS=[r"AMPOLLA",r"TABLETA",r"CAPSULA",r"JARABE",r"SUSPENSION",r"INYECTABLE",r"\bVIAL\b",r"HEPARINA",r"MEROPENEM",r"CEFTRIAXONA",r"DEXAMETASONA",r"CLINDAMICINA",r"VANCOMICINA",r"PARACETAMOL",r"TRAMADOL",r"ALCOHOL",r"ONDANSETRON",r"OMEPRAZOL",r"DIPIRONA",r"CEFAZOLINA",r"NAPROXENO",r"PREGABALINA",r"TAPENTADOL",r"LORAZEPAM",r"QUETIAPINA",r"NOREPINEFRINA",r"VASOPRESINA",r"MIDAZOLAM",r"FENTANYL",r"ACIDO TRANEXAMICO",r"SULBACTAM",r"RINGER",r"CLORURO DE SODIO",r"TOXOIDE TETANICO",r"DEXMEDETOMIDINA",r"POTASIO CLORURO",r"LIDOCAINA",r"RIFAMICINA",r"XENETIX"]
TYPE2_PATTERNS=[
    r"CURACION",r"RADIOGRAFIA",r"TOMOGRAFIA",r"RESONANCIA",r"ECOGRAFIA",r"CONSULTA",r"TERAPIA",r"CIRUGIA",
    r"GLUCOMETRIA",r"ELECTROCARDIOGRAMA",r"PORTATILES",r"HABITACION",r"SALA ESPECIAL",r"SUERO ORINA Y OTROS",
    r"CUADRO HEMATICO"
]
TYPE8_PATTERNS=[r"NO INCLUIDO EN EL MANUAL TARIFARIO",r"NO INCLUIDO EN EL MANUAL",r"\bNO PBS\b",r"\bNO POS\b"]

def infer_target_service_type(descripcion_item:str,tipo_elemento:str="",descripcion_glosa:str="")->Tuple[Optional[str],List[str],str]:
    desc=norm_text(descripcion_item)
    tipo_el=norm_text(tipo_elemento)
    rules=[]
    # lexical truth first
    if has_any(desc, TYPE4_PATTERNS):
        return "4", ["TIPO_4_POR_TRANSPORTE_SECUNDARIO"], "alta"
    if has_any(desc, TYPE3_PATTERNS):
        return "3", ["TIPO_3_POR_TRANSPORTE_PRIMARIO"], "alta"
    if has_any(desc, TYPE5_PATTERNS):
        return "5", ["TIPO_5_POR_NUTRICION"], "alta"
    if has_any(desc, TYPE6_PATTERNS):
        return "6", ["TIPO_6_POR_DISPOSITIVO"], "alta"
    if has_any(desc, TYPE7_TRUE_PATTERNS):
        return "7", ["TIPO_7_POR_OSTEOSINTESIS_REAL"], "alta"
    if has_any(desc, TYPE1_PATTERNS):
        return "1", ["TIPO_1_POR_MEDICAMENTO"], "alta"
    if has_any(desc, TYPE2_PATTERNS):
        return "2", ["TIPO_2_POR_PROCEDIMIENTO"], "media"
    # avoid deriving 8 from generic 2110 text menu
    if has_any(desc, TYPE8_PATTERNS):
        return "8", ["TIPO_8_POR_TEXTO_EXPLICITO"], "media"

    # explicit excel as fallback, except singular/plural insumo not auto=>5
    tipo_map={
        "MEDICAMENTOS":"1","MEDICAMENTO":"1",
        "DISPOSITIVOS MEDICOS":"6","DISPOSITIVO MEDICO":"6",
        "MATERIAL DE OSTEOSINTESIS":"7","OSTEOSINTESIS":"7",
        "PROCEDIMIENTOS":"2","PROCEDIMIENTO":"2",
        "TRANSPORTE PRIMARIO":"3","TRANSPORTE SECUNDARIO":"4",
        "NO INCLUIDO MANUAL TARIFARIO":"8","NO INCLUIDO MANUAL TARIFARIO ":"8",
    }
    if tipo_el in tipo_map:
        return tipo_map[tipo_el], ["TIPO_POR_EXCEL_COMO_FALLBACK"], "media"
    if tipo_el in {"INSUMO","INSUMOS"}:
        return None, ["INSUMO_NO_SE_ASIGNA_A_5_SIN_NUTRICION"], "baja"
    return None, rules, "baja"

def invoice_rows(rows, factura):
    f=str(factura).strip()
    return [(i,r) for i,r in enumerate(rows) if str(r[IDX_FACTURA]).strip()==f]

def match_candidate_line(glosa, rows):
    inv_rows=invoice_rows(rows,glosa.factura)
    logs=[]
    if not inv_rows: return None, ["No hay líneas de esa factura en FURIPS."]
    code=str(glosa.codigo_elemento or "").strip()
    desc=norm_text(glosa.descripcion_elemento or "")
    val=glosa.valor_glosado
    def exact_value(row):
        if val is None: return True
        return abs(get_row_total(row)-float(val))<0.01
    if code:
        cand=[(i,r) for i,r in inv_rows if str(r[IDX_CODIGO]).strip()==code and exact_value(r)]
        if len(cand)==1: return cand[0][0], ["MATCH_CODIGO_Y_VALOR"]
        if len(cand)>1: logs.append("Múltiples líneas con mismo código y valor.")
    if desc:
        cand=[(i,r) for i,r in inv_rows if norm_text(r[IDX_DESCRIPCION])==desc and exact_value(r)]
        if len(cand)==1: return cand[0][0], ["MATCH_DESCRIPCION_Y_VALOR"]
        if len(cand)>1: logs.append("Múltiples líneas con misma descripción y valor.")
    if code:
        cand=[(i,r) for i,r in inv_rows if str(r[IDX_CODIGO]).strip()==code]
        if len(cand)==1: return cand[0][0], ["MATCH_CODIGO"]
        if len(cand)>1: logs.append("Múltiples líneas con mismo código.")
    if desc:
        cand=[(i,r) for i,r in inv_rows if norm_text(r[IDX_DESCRIPCION])==desc]
        if len(cand)==1: return cand[0][0], ["MATCH_DESCRIPCION"]
        if len(cand)>1: logs.append("Múltiples líneas con misma descripción.")
    return None, (logs or ["No hubo match único."])

def resolve_glosa_2110(glosa, rows):
    idx, match_rules = match_candidate_line(glosa, rows)
    if idx is None:
        return Decision("REQUIERE_REVISION","SIN_MATCH_UNICO",None,None,"No se pudo identificar una única línea a corregir en FURIPS.","baja",match_rules)
    target_type, type_rules, confidence = infer_target_service_type(glosa.descripcion_elemento, glosa.tipo_elemento, glosa.descripcion_glosa)
    if not target_type:
        return Decision("REQUIERE_REVISION","TIPO_DESTINO_NO_INFERIBLE",None,idx,"No se pudo inferir con seguridad el tipo de servicio correcto.","baja",match_rules+type_rules)
    current_type=str(rows[idx][IDX_TIPO]).strip()
    if current_type==target_type:
        return Decision("SUBSANADO_FIRME","SIN_CAMBIO_YA_CORRECTO",target_type,idx,f"La línea ya está en el tipo correcto ({target_type}).",confidence,match_rules+type_rules+["TIPO_YA_CORRECTO"])
    return Decision("SUBSANADO_FIRME","CAMBIAR_TIPO",target_type,idx,f"Cambiar tipo de servicio de {current_type} a {target_type}.",confidence,match_rules+type_rules)

NON_PROC_2108_ALLOWED={"MEDICAMENTOS","MEDICAMENTO","DISPOSITIVOS MEDICOS","DISPOSITIVO MEDICO","MATERIAL DE OSTEOSINTESIS","OSTEOSINTESIS","INSUMO","INSUMOS"}
def resolve_glosa_2108_nonproc(glosa, rows, invoice_text=""):
    tipo_el=norm_text(glosa.tipo_elemento)
    if tipo_el not in NON_PROC_2108_ALLOWED:
        return Decision("REQUIERE_REVISION","TIPO_ELEMENTO_NO_APLICA",None,None,"Esta 2108 no corresponde a la ruta no quirúrgica segura.","baja",["RUTA_NO_QUIRURGICA_NO_APLICA"])
    if requires_more_supports(glosa.descripcion_glosa):
        return Decision("NO_SUBSANABLE_AUTOMATICO","REQUIERE_MAS_SOPORTES",None,None,"La glosa solicita soportes adicionales distintos a la factura.","alta",["GLOSA_PIDE_MAS_SOPORTES"])
    if is_type_service_issue(glosa.descripcion_glosa):
        decision=resolve_glosa_2110(glosa, rows); decision.reglas=["2108_REDIRIGIDA_A_CAMBIO_TIPO"]+decision.reglas; return decision
    idx, match_rules = match_candidate_line(glosa, rows)
    if idx is None:
        return Decision("REQUIERE_REVISION","SIN_MATCH_UNICO",None,None,"No se pudo identificar una única línea del item en FURIPS.","baja",match_rules)
    target_type, type_rules, confidence = infer_target_service_type(glosa.descripcion_elemento or rows[idx][IDX_DESCRIPCION], glosa.tipo_elemento, glosa.descripcion_glosa)
    if not target_type:
        return Decision("REQUIERE_REVISION","TIPO_DESTINO_NO_INFERIBLE",None,idx,"No se pudo inferir el tipo destino solo con factura.","baja",match_rules+type_rules)
    current_type=str(rows[idx][IDX_TIPO]).strip()
    if current_type==target_type:
        return Decision("SUBSANADO_FIRME","SIN_CAMBIO_YA_CORRECTO",target_type,idx,f"La línea ya está en el tipo correcto ({target_type}).",confidence,match_rules+type_rules+["TIPO_YA_CORRECTO"])
    return Decision("SUBSANADO_FIRME","CAMBIAR_TIPO",target_type,idx,f"2108 no quirúrgica resuelta como cambio de tipo {current_type} -> {target_type}.",confidence,match_rules+type_rules+["2108_NO_QUIRURGICA_POR_FACTURA"])

def apply_decision(rows, decision):
    out=[list(r) for r in rows]
    if decision.accion=="CAMBIAR_TIPO" and decision.matched_index is not None and decision.nuevo_tipo:
        out[decision.matched_index][IDX_TIPO]=str(decision.nuevo_tipo)
    return out

def process_glosa_batch(glosas, rows, invoice_text_by_factura=None):
    invoice_text_by_factura=invoice_text_by_factura or {}
    decisions=[]; work=[list(r) for r in rows]
    for glosa in glosas:
        if str(glosa.codigo_glosa).strip()=="2110":
            decision=resolve_glosa_2110(glosa, work)
        elif str(glosa.codigo_glosa).strip()=="2108":
            decision=resolve_glosa_2108_nonproc(glosa, work, invoice_text_by_factura.get(glosa.factura,""))
        else:
            decision=Decision("REQUIERE_REVISION","CODIGO_GLOSA_NO_APLICA",None,None,"Este script solo resuelve 2108 no quirúrgica y 2110.","baja",["GLOSA_NO_APLICA"])
        decisions.append(decision)
        work=apply_decision(work, decision)
    return decisions, work
