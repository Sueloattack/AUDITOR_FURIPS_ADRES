import openpyxl, re, os
p = r"c:\laragon\www\PRUEBAS FURIPS 2\AUDITOR_FURIPS_ADRES\testjuanito2.xlsx"
if not os.path.exists(p):
    p = "testjuanito2.xlsx"
print('path', os.path.abspath(p), 'exists', os.path.exists(p))
wb = openpyxl.load_workbook(p, data_only=True)
for ws in wb.worksheets:
    print('\n=== SHEET', ws.title, 'rows', ws.max_row, 'cols', ws.max_column)
    for r in range(1, min(ws.max_row, 30)+1):
        vals=[]
        for c in range(1, ws.max_column+1):
            v = ws.cell(r,c).value
            if v is None:
                continue
            s = str(v).strip()
            if s:
                vals.append((c,s))
        if vals:
            print('row', r, vals[:20])
    print('--- label hits ---')
    for r in range(1, min(ws.max_row, 120)+1):
        for c in range(1, ws.max_column+1):
            v=ws.cell(r,c).value
            if v is None:
                continue
            s=str(v)
            low=s.lower()
            if re.search(r'radic|factura', low):
                print(f'r{r}c{c}: {s}')
