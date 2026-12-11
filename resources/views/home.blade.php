<!DOCTYPE html>
<html lang="es" class="dark">
<head>
    <meta charset="UTF-8"/>
    <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
    <title>Auditor FURIPS ADRES V4.0</title>
    <meta name="description" content="Sistema auditor inteligente para validacion y correccion de archivos FURIPS segun Anexo Tecnico ADRES Colombia."/>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet"/>
    <script>
        tailwind.config = {
            darkMode: 'class',
            theme: {
                extend: {
                    fontFamily: { sans: ['Inter','sans-serif'], mono: ['JetBrains Mono','monospace'] },
                    colors: {
                        brand: { 50:'#eff6ff',100:'#dbeafe',200:'#bfdbfe',300:'#93c5fd',400:'#60a5fa',500:'#3b82f6',600:'#2563eb',700:'#1d4ed8',800:'#1e40af',900:'#1e3a8a' },
                        surface: { 950:'#020617',900:'#0f172a',800:'#1e293b',700:'#334155',600:'#475569',500:'#64748b' }
                    }
                }
            }
        }
    </script>
    <style>
        * { box-sizing: border-box; }
        body { font-family: 'Inter', sans-serif; }
        .gradient-bg { background: linear-gradient(135deg, #020617 0%, #0f172a 30%, #111827 70%, #0f172a 100%); }
        .glass { background: rgba(15,23,42,0.68); backdrop-filter: blur(14px); border: 1px solid rgba(148,163,184,0.14); }
        .drop-zone { border: 2px dashed rgba(96,165,250,0.4); transition: all 0.3s ease; }
        .drop-zone:hover, .drop-zone.dragover { border-color: #60a5fa; background: rgba(96,165,250,0.08); }
        .drop-zone.has-file { border-color: #34d399; border-style: solid; background: rgba(52,211,153,0.06); }
        .console { background: #020617; font-family: 'JetBrains Mono', monospace; font-size: 12px; line-height: 1.7; }
        .log-INFO { color: #94a3b8; }
        .log-ERROR { color: #f87171; }
        .log-ADVERTENCIA { color: #fbbf24; }
        .pulse-ring { animation: pulse-ring 1.5s cubic-bezier(0.215, 0.61, 0.355, 1) infinite; }
        @keyframes pulse-ring { 0%{transform:scale(.95);box-shadow:0 0 0 0 rgba(59,130,246,.7)} 70%{transform:scale(1);box-shadow:0 0 0 10px rgba(59,130,246,0)} 100%{transform:scale(.95);box-shadow:0 0 0 0 rgba(59,130,246,0)} }
        .step-active .step-circle { background: #3b82f6; box-shadow: 0 0 20px rgba(59,130,246,0.5); }
        .step-done .step-circle { background: #10b981; }
        .step-circle { width:32px; height:32px; border-radius:50%; background:#334155; display:flex; align-items:center; justify-content:center; font-size:13px; font-weight:700; transition:all 0.4s; }
        .fade-in { animation: fadeIn 0.4s ease; }
        @keyframes fadeIn { from{opacity:0;transform:translateY(8px)} to{opacity:1;transform:translateY(0)} }
        .btn-primary { background: linear-gradient(135deg, #2563eb, #1d4ed8); transition: all 0.3s; }
        .btn-primary:hover:not(:disabled) { background: linear-gradient(135deg, #3b82f6, #2563eb); transform: translateY(-1px); box-shadow: 0 8px 24px rgba(37,99,235,0.4); }
        .btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
        .stat-card { background: linear-gradient(135deg, rgba(30,41,59,0.8), rgba(15,23,42,0.8)); }
        .status-metric { background: linear-gradient(160deg, rgba(15,23,42,0.85), rgba(30,41,59,0.92)); border: 1px solid rgba(148,163,184,0.12); }
        .access-card { background: linear-gradient(160deg, rgba(15,23,42,0.78), rgba(30,41,59,0.84)); border: 1px solid rgba(148,163,184,0.12); }
        ::-webkit-scrollbar { width: 6px; } ::-webkit-scrollbar-track { background: #1e293b; } ::-webkit-scrollbar-thumb { background: #475569; border-radius: 3px; }
    </style>
</head>
<body class="gradient-bg min-h-screen text-slate-100">

<header class="border-b border-slate-800 sticky top-0 z-50" style="background:rgba(2,6,23,0.92);backdrop-filter:blur(16px)">
    <div class="max-w-7xl mx-auto px-6 py-4 flex flex-wrap items-center justify-between gap-4">
        <div class="flex items-center gap-3">
            <div class="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-blue-500/30">
                <svg class="w-6 h-6 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"/></svg>
            </div>
            <div>
                <h1 class="text-lg font-bold text-white tracking-tight">Auditor FURIPS ADRES</h1>
                <p class="text-xs text-slate-400 font-medium">V4.0 · Laravel 11 · Motor migrado</p>
            </div>
        </div>
        <div class="flex items-center gap-3 flex-wrap justify-end">
            <a href="{{ $apiBaseUrl }}/status" class="px-3 py-1.5 rounded-lg glass text-slate-200 hover:text-white text-sm font-medium transition-all">/api/status</a>
            <a href="{{ $apiBaseUrl }}/jobs" class="px-3 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all">Jobs</a>
            <button id="btn-test-db" onclick="testDB()" class="flex items-center gap-2 px-3 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all hover:border-slate-600">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 7v10c0 2.21 3.582 4 8 4s8-1.79 8-4V7M4 7c0 2.21 3.582 4 8 4s8-1.79 8-4M4 7c0-2.21 3.582 4 8 4"/></svg>
                Probar BD
            </button>
            <div id="db-status" class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium glass">
                <span class="w-2 h-2 rounded-full bg-slate-500"></span>
                <span class="text-slate-400">Base de datos</span>
            </div>
        </div>
    </div>
</header>

<main class="max-w-7xl mx-auto px-6 py-8 space-y-8">
    <section class="grid grid-cols-1 xl:grid-cols-[1.4fr,0.9fr] gap-6 items-stretch">
        <div class="glass rounded-3xl p-7 relative overflow-hidden">
            <div class="absolute -top-16 -right-16 w-56 h-56 rounded-full bg-cyan-500/10 blur-3xl"></div>
            <div class="absolute -bottom-16 left-1/3 w-56 h-56 rounded-full bg-blue-500/10 blur-3xl"></div>
            <div class="relative">
                <span class="inline-flex items-center gap-2 rounded-full border border-cyan-400/20 bg-cyan-400/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.24em] text-cyan-200">Entrada operativa del motor migrado</span>
                <h2 class="mt-5 text-4xl md:text-5xl font-extrabold leading-tight bg-gradient-to-r from-blue-300 via-cyan-200 to-emerald-300 bg-clip-text text-transparent">Sistema de Auditoria Inteligente</h2>
                <p class="mt-4 max-w-3xl text-slate-300 text-base md:text-lg leading-7">La portada Laravel ya concentra la experiencia del legacy: puedes subir FURIPS, Excel y PDFs, reacondicionar, auditar, validar y descargar resultados sin salir de la URL limpia.</p>
                <div class="mt-6 flex flex-wrap gap-3 text-sm text-slate-300">
                    <span class="rounded-full border border-slate-700 bg-slate-900/60 px-3 py-1.5">PHP {{ $status['runtime']['php_version'] ?? 'n/d' }}</span>
                    <span class="rounded-full border border-slate-700 bg-slate-900/60 px-3 py-1.5">{{ $status['runtime']['sapi'] ?? 'n/d' }}</span>
                    <span class="rounded-full border border-slate-700 bg-slate-900/60 px-3 py-1.5">{{ $status['runtime']['os_family'] ?? 'n/d' }}</span>
                    <span class="rounded-full border border-emerald-500/20 bg-emerald-500/10 px-3 py-1.5 text-emerald-200">{{ ($status['ok'] ?? false) ? 'Motor activo' : 'Revisar estado' }}</span>
                </div>
            </div>
        </div>
        <div class="grid gap-4">
            <div class="status-metric rounded-2xl p-5">
                <p class="text-xs uppercase tracking-[0.18em] text-slate-400">Como entrar al programa</p>
                <p class="mt-3 text-sm text-slate-300">Apache limpio: <span class="font-mono text-cyan-200">{{ $laragonBaseUrl }}/</span></p>
                <p class="mt-2 text-sm text-slate-300">Artisan x86: <span class="font-mono text-cyan-200">{{ $artisanLocalBaseUrl }}/</span></p>
                @if ($laragonLanBaseUrl)
                    <p class="mt-2 text-sm text-slate-300">IP local: <span class="font-mono text-cyan-200">{{ $laragonLanBaseUrl }}/</span></p>
                @endif
            </div>
            <div class="status-metric rounded-2xl p-5">
                <p class="text-xs uppercase tracking-[0.18em] text-slate-400">Estado funcional</p>
                <p class="mt-3 text-sm text-slate-300">`reacondicionar`, `process`, `validar` y descargas ya viven en Laravel. Lo pendiente esta concentrado en heuristicas profundas, OCR y colas reales.</p>
            </div>
            <div class="status-metric rounded-2xl p-5">
                <p class="text-xs uppercase tracking-[0.18em] text-slate-400">Host actual detectado</p>
                <p class="mt-3 font-mono text-sm text-cyan-200">{{ $currentBaseUrl }}/</p>
                <p class="mt-2 text-xs text-slate-400">Fallback: {{ $legacyPublicBaseUrl }}/</p>
            </div>
        </div>
    </section>

    <section class="glass rounded-2xl p-6">
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
            <div>
                <h3 class="text-xl font-bold text-white">Como entrar al programa</h3>
                <p class="mt-2 text-sm text-slate-400">Usa Apache con la URL limpia o el servidor embebido con <span class="font-mono text-slate-200">.\scripts\serve-x86.ps1</span>.</p>
            </div>
            <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 w-full lg:w-auto lg:min-w-[60%]">
                <div class="access-card rounded-2xl p-4">
                    <strong class="text-sm text-white block mb-2">Apache localhost</strong>
                    <span class="text-xs font-mono text-cyan-200">{{ $laragonBaseUrl }}/</span>
                </div>
                <div class="access-card rounded-2xl p-4">
                    <strong class="text-sm text-white block mb-2">Apache LAN</strong>
                    <span class="text-xs font-mono text-cyan-200">{{ $laragonLanBaseUrl ? $laragonLanBaseUrl . '/' : 'IP local no detectada' }}</span>
                </div>
                <div class="access-card rounded-2xl p-4">
                    <strong class="text-sm text-white block mb-2">Artisan localhost</strong>
                    <span class="text-xs font-mono text-cyan-200">{{ $artisanLocalBaseUrl }}/</span>
                </div>
                <div class="access-card rounded-2xl p-4">
                    <strong class="text-sm text-white block mb-2">Artisan LAN</strong>
                    <span class="text-xs font-mono text-cyan-200">{{ $artisanLanBaseUrl ? $artisanLanBaseUrl . '/' : 'Levanta con host 0.0.0.0' }}</span>
                </div>
            </div>
        </div>
    </section>

    <div class="text-center space-y-3 py-2">
        <div class="flex justify-center gap-2 mt-1">
            <button id="tab-auditoria-btn" onclick="switchTab('auditoria')" class="px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium transition-all">Auditoria</button>
            <button id="tab-validador-btn" onclick="switchTab('validador')" class="px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all">Validador Pre-Envio</button>
            <button id="tab-previ-btn" onclick="switchTab('previ')" class="px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all">Furips Previ</button>
        </div>
        <p class="text-slate-400 text-sm max-w-3xl mx-auto leading-relaxed">Carga los archivos FURIPS y el Excel de glosas. El sistema validara, corregira y reconstruira las lineas segun la Seccion 3.5 del Anexo Tecnico ADRES.</p>
    </div>

    <div class="glass rounded-2xl p-6">
        <div class="flex items-center justify-between relative">
            <div class="absolute top-4 left-0 right-0 h-0.5 bg-slate-700 z-0 mx-16"></div>
            <div id="step-1" class="step-active flex flex-col items-center gap-2 z-10 cursor-default"><div class="step-circle text-white">1</div><span class="text-xs font-medium text-slate-300 text-center">Cargar<br/>Archivos</span></div>
            <div id="step-2" class="flex flex-col items-center gap-2 z-10 cursor-default"><div class="step-circle text-slate-400">2</div><span class="text-xs font-medium text-slate-500 text-center">Procesar<br/>Glosas</span></div>
            <div id="step-3" class="flex flex-col items-center gap-2 z-10 cursor-default"><div class="step-circle text-slate-400">3</div><span class="text-xs font-medium text-slate-500 text-center">Validar<br/>& Corregir</span></div>
            <div id="step-4" class="flex flex-col items-center gap-2 z-10 cursor-default"><div class="step-circle text-slate-400">4</div><span class="text-xs font-medium text-slate-500 text-center">Descargar<br/>Resultados</span></div>
        </div>
    </div>

    <div id="tab-auditoria">
        <div id="section-upload" class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-blue-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-blue-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">FURIPS 1</h3><p class="text-xs text-slate-500">102 columnas · Hospitalizacion</p></div></div>
                <div id="dz-furips1" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-furips1').click()" ondragover="dragOver(event,'dz-furips1')" ondragleave="dragLeave('dz-furips1')" ondrop="dropFile(event,'dz-furips1','file-furips1')">
                    <svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg>
                    <p id="label-furips1" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.txt</p>
                </div>
                <input id="file-furips1" type="file" accept=".txt" class="hidden" onchange="onFileSelected(this, 'dz-furips1', 'label-furips1')"/>
            </div>

            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-violet-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-violet-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">FURIPS 2</h3><p class="text-xs text-slate-500">9 columnas · Procedimientos</p></div></div>
                <div id="dz-furips2" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-furips2').click()" ondragover="dragOver(event,'dz-furips2')" ondragleave="dragLeave('dz-furips2')" ondrop="dropFile(event,'dz-furips2','file-furips2')">
                    <svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg>
                    <p id="label-furips2" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.txt</p>
                </div>
                <input id="file-furips2" type="file" accept=".txt" class="hidden" onchange="onFileSelected(this, 'dz-furips2', 'label-furips2')"/>
            </div>

            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-emerald-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">Excel de Glosas</h3><p class="text-xs text-slate-500">ADRES · .xlsx / .xls</p></div></div>
                <div id="dz-excel" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-excel').click()" ondragover="dragOver(event,'dz-excel')" ondragleave="dragLeave('dz-excel')" ondrop="dropFile(event,'dz-excel','file-excel')">
                    <svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg>
                    <p id="label-excel" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.xlsx / .xls</p>
                </div>
                <input id="file-excel" type="file" accept=".xlsx,.xls" class="hidden" onchange="onFileSelected(this, 'dz-excel', 'label-excel')"/>
            </div>

            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-rose-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-rose-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">Facturas PDF</h3><p class="text-xs text-slate-500">Opcional · Auditoria OCR</p></div></div>
                <div id="dz-pdf" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-pdf').click()" ondragover="dragOver(event,'dz-pdf')" ondragleave="dragLeave('dz-pdf')" ondrop="dropFile(event,'dz-pdf','file-pdf')">
                    <svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg>
                    <p id="label-pdf" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.pdf</p>
                </div>
                <input id="file-pdf" type="file" accept=".pdf" multiple class="hidden" onchange="onFileSelected(this, 'dz-pdf', 'label-pdf')"/>
            </div>
        </div>

        <div class="glass rounded-2xl p-5 space-y-3 mt-4">
            <div class="flex items-start justify-between gap-4">
                <div>
                    <h3 class="text-sm font-semibold text-white">Facturas Objetivo</h3>
                    <p class="text-xs text-slate-400 mt-1">Opcional. Pega una lista desde Excel, una factura por linea. Si lo dejas vacio, el sistema procesara todo el Excel.</p>
                </div>
                <div id="facturas-objetivo-resumen" class="text-xs text-cyan-300 font-medium text-right">Sin filtro dirigido</div>
            </div>
            <textarea id="facturas-objetivo" rows="5" spellcheck="false" placeholder="FECR335242&#10;FECR337149" class="w-full rounded-xl border border-slate-700 bg-slate-950/60 px-4 py-3 text-sm text-slate-100 placeholder:text-slate-500 outline-none transition-all focus:border-cyan-400 focus:ring-2 focus:ring-cyan-500/20 font-mono"></textarea>
        </div>

        <div class="flex justify-center mt-6 flex-wrap gap-3">
            <button id="btn-reacondicionar" onclick="iniciarReacondicionamiento()" disabled class="btn-primary disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-3 px-8 py-4 rounded-2xl text-white font-bold text-base shadow-xl transition-all">Reacondicionar</button>
            <button id="btn-auditar" onclick="iniciarAuditoria()" disabled class="btn-primary disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-3 px-8 py-4 rounded-2xl text-white font-bold text-base shadow-xl transition-all">Comenzar Auditoria</button>
        </div>

        <div class="flex justify-center">
            <div id="reac-downloads" class="hidden mt-3 flex flex-wrap justify-center gap-3">
                <button id="btn-dl-furips1-reac" onclick="descargar('furips1_reac')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-sky-700 hover:bg-sky-600 text-white font-semibold text-sm transition-all shadow-lg">Descargar FURIPS 1 Reacondicionado</button>
                <button id="btn-dl-furips2-reac" onclick="descargar('furips2_reac')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-indigo-700 hover:bg-indigo-600 text-white font-semibold text-sm transition-all shadow-lg">Descargar FURIPS 2 Reacondicionado</button>
                <button id="btn-dl-reporte-reac" onclick="descargar('reporte_reac')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-700 hover:bg-emerald-600 text-white font-semibold text-sm transition-all shadow-lg">Descargar Excel Reacondicionamiento</button>
            </div>
        </div>

        <div id="section-console" class="hidden fade-in mt-6">
            <div class="glass rounded-2xl overflow-hidden">
                <div class="px-5 py-3 border-b border-slate-800 flex items-center justify-between">
                    <div class="flex items-center gap-3"><div class="flex gap-1.5"><span class="w-3 h-3 rounded-full bg-red-500/70"></span><span class="w-3 h-3 rounded-full bg-yellow-500/70"></span><span class="w-3 h-3 rounded-full bg-green-500/70"></span></div><span class="text-xs font-medium text-slate-400 font-mono">Auditor Pipeline · Log en tiempo real</span></div>
                    <div id="console-badge" class="flex items-center gap-1.5 text-xs text-blue-400 font-medium"><span id="running-dot" class="w-2 h-2 rounded-full bg-blue-400 pulse-ring"></span>Procesando...</div>
                </div>
                <div id="console-log" class="console p-5 h-80 overflow-y-auto space-y-0.5"></div>
            </div>
        </div>

        <div id="section-results" class="hidden fade-in mt-6">
            <div class="glass rounded-2xl p-6 space-y-6">
                <div class="flex items-center gap-3"><div class="w-10 h-10 rounded-xl bg-emerald-500/20 flex items-center justify-center"><svg class="w-6 h-6 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"/></svg></div><div><h3 class="text-lg font-bold text-white">Auditoria Completada</h3><p class="text-xs text-slate-400">Los archivos estan listos para descargar</p></div></div>
                <div id="stats-grid" class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3"></div>
                <div class="flex flex-wrap gap-3">
                    <button id="btn-dl-furips1-final" onclick="descargar('furips1_reac')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-sky-600 hover:bg-sky-500 text-white font-semibold text-sm transition-all shadow-lg">FURIPS 1 Final</button>
                    <button id="btn-dl-furips2" onclick="descargar('furips2')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-violet-600 hover:bg-violet-500 text-white font-semibold text-sm transition-all shadow-lg">FURIPS 2 Corregido</button>
                    <button id="btn-dl-reporte" onclick="descargar('reporte')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-sm transition-all shadow-lg">Reporte Auditoria</button>
                    <button onclick="resetearUI()" class="flex items-center gap-2 px-5 py-3 rounded-xl glass hover:bg-slate-700 text-slate-300 font-semibold text-sm transition-all">Nueva Auditoria</button>
                </div>
            </div>
        </div>

        <div id="section-error" class="hidden fade-in mt-6">
            <div class="glass rounded-2xl p-6 border border-red-500/20"><div class="flex items-start gap-3"><div class="w-10 h-10 rounded-xl bg-red-500/20 flex items-center justify-center flex-shrink-0 mt-0.5"><svg class="w-6 h-6 text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg></div><div><h3 class="text-lg font-bold text-red-400">Error en el Proceso</h3><p id="error-msg" class="text-sm text-slate-400 mt-1"></p><button onclick="resetearUI()" class="mt-3 px-4 py-2 rounded-lg bg-red-600/20 hover:bg-red-600/30 text-red-300 text-sm font-medium transition-all">Intentar de nuevo</button></div></div></div>
        </div>
    </div>

    <div id="tab-validador" class="hidden">
        <div class="text-center space-y-3 py-4">
            <h3 class="text-2xl font-bold bg-gradient-to-r from-emerald-400 via-green-300 to-teal-400 bg-clip-text text-transparent">Validador Pre-Envio · Circular 022 ADRES</h3>
            <p class="text-slate-400 text-sm max-w-xl mx-auto leading-relaxed">Carga tus archivos FURIPS y verifica que cumplan las reglas estructurales y de coherencia disponibles hoy en Laravel.</p>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-emerald-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">FURIPS 1</h3><p class="text-xs text-slate-500">102 columnas · .txt</p></div></div>
                <div id="dz-val-furips1" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-val-furips1').click()" ondragover="dragOver(event,'dz-val-furips1')" ondragleave="dragLeave('dz-val-furips1')" ondrop="dropFile(event,'dz-val-furips1','file-val-furips1')"><svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg><p id="label-val-furips1" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.txt</p></div>
                <input id="file-val-furips1" type="file" accept=".txt" class="hidden" onchange="onFileSelectedVal(this, 'dz-val-furips1', 'label-val-furips1')"/>
            </div>
            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-teal-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-teal-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">FURIPS 2</h3><p class="text-xs text-slate-500">9 columnas · .txt</p></div></div>
                <div id="dz-val-furips2" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-val-furips2').click()" ondragover="dragOver(event,'dz-val-furips2')" ondragleave="dragLeave('dz-val-furips2')" ondrop="dropFile(event,'dz-val-furips2','file-val-furips2')"><svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg><p id="label-val-furips2" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.txt</p></div>
                <input id="file-val-furips2" type="file" accept=".txt" class="hidden" onchange="onFileSelectedVal(this, 'dz-val-furips2', 'label-val-furips2')"/>
            </div>
            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-rose-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-rose-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">Facturas PDF</h3><p class="text-xs text-slate-500">Opcional · .pdf</p></div></div>
                <div id="dz-val-pdf" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-val-pdf').click()" ondragover="dragOver(event,'dz-val-pdf')" ondragleave="dragLeave('dz-val-pdf')" ondrop="dropFile(event,'dz-val-pdf','file-val-pdf')"><svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg><p id="label-val-pdf" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.pdf</p></div>
                <input id="file-val-pdf" type="file" accept=".pdf" multiple class="hidden" onchange="onFileSelectedVal(this, 'dz-val-pdf', 'label-val-pdf')"/>
            </div>
        </div>

        <div class="flex justify-center mt-6"><button id="btn-validar" onclick="iniciarValidacion()" disabled class="btn-primary disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-3 px-8 py-4 rounded-2xl text-white font-bold text-base shadow-xl transition-all" style="background: linear-gradient(135deg, #059669, #047857);">Validar Planos</button></div>

        <div id="section-val-console" class="hidden fade-in mt-6"><div class="glass rounded-2xl overflow-hidden"><div class="px-5 py-3 border-b border-slate-800 flex items-center justify-between"><div class="flex items-center gap-3"><div class="flex gap-1.5"><span class="w-3 h-3 rounded-full bg-red-500/70"></span><span class="w-3 h-3 rounded-full bg-yellow-500/70"></span><span class="w-3 h-3 rounded-full bg-green-500/70"></span></div><span class="text-xs font-medium text-slate-400 font-mono">Validador Circular 022 · Log en tiempo real</span></div><div id="val-console-badge" class="flex items-center gap-1.5 text-xs text-emerald-400 font-medium"><span id="val-running-dot" class="w-2 h-2 rounded-full bg-emerald-400 pulse-ring"></span>Validando...</div></div><div id="val-console-log" class="console p-5 h-80 overflow-y-auto space-y-0.5"></div></div></div>

        <div id="section-val-results" class="hidden fade-in mt-6"><div class="glass rounded-2xl p-6 space-y-6"><div class="flex items-center gap-3"><div id="val-result-icon" class="w-10 h-10 rounded-xl bg-emerald-500/20 flex items-center justify-center"><svg class="w-6 h-6 text-emerald-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"/></svg></div><div><h3 id="val-result-title" class="text-lg font-bold text-white">Validacion Completada</h3><p id="val-result-sub" class="text-xs text-slate-400"></p></div></div><div id="val-stats-grid" class="grid grid-cols-2 md:grid-cols-4 gap-3"></div><div class="overflow-x-auto"><table class="w-full text-sm text-left"><thead class="text-xs text-slate-400 uppercase bg-slate-800/50"><tr><th class="px-3 py-2 rounded-tl-lg">Severidad</th><th class="px-3 py-2">Regla</th><th class="px-3 py-2">Factura</th><th class="px-3 py-2">Linea</th><th class="px-3 py-2">Campo</th><th class="px-3 py-2 rounded-tr-lg">Mensaje</th></tr></thead><tbody id="val-findings-tbody"></tbody></table></div><div class="flex flex-wrap gap-3"><button id="btn-dl-val-reporte" onclick="descargarReporteValidacion()" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-semibold text-sm transition-all shadow-lg">Descargar Reporte Excel</button><button onclick="resetearValidador()" class="flex items-center gap-2 px-5 py-3 rounded-xl glass hover:bg-slate-700 text-slate-300 font-semibold text-sm transition-all">Nueva Validacion</button></div></div></div>
    </div>

    <div id="tab-previ" class="hidden">
        <div class="text-center space-y-3 py-4">
            <h3 class="text-2xl font-bold bg-gradient-to-r from-amber-300 via-orange-300 to-rose-300 bg-clip-text text-transparent">Furips Previ · Correccion guiada por Consolidado</h3>
            <p class="text-slate-400 text-sm max-w-3xl mx-auto leading-relaxed">Sube un ZIP con tus pares <span class="font-mono text-slate-200">*_FURIPS1.txt</span> y <span class="font-mono text-slate-200">*_FURIPS2.txt</span> junto con el <span class="font-mono text-slate-200">Consolidado.csv</span> del mismo cargue. Esta pantalla solo corre con esos dos archivos, no usa PDFs y ya no cae al <span class="font-mono text-slate-200">Consolidado.csv</span> de la raiz.</p>
        </div>

        <div class="grid grid-cols-1 xl:grid-cols-3 gap-4 mb-4">
            <div class="glass rounded-2xl p-5 border border-amber-500/20 space-y-3">
                <p class="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Flujo exacto</p>
                <ol class="space-y-2 text-sm text-slate-300 list-decimal list-inside">
                    <li>Carga el ZIP del lote que quieres corregir.</li>
                    <li>Carga el <span class="font-mono text-slate-200">Consolidado.csv</span> del mismo envio.</li>
                    <li>Procesa, revisa el log y descarga el ZIP corregido con su reporte.</li>
                </ol>
            </div>
            <div class="glass rounded-2xl p-5 border border-emerald-500/20 space-y-3">
                <p class="text-xs font-semibold uppercase tracking-[0.18em] text-emerald-300">Reglas activas hoy</p>
                <ul class="space-y-2 text-sm text-slate-300 list-disc list-inside">
                    <li>CUPS quirurgico invalido: normaliza el bloque y fija <span class="font-mono text-slate-200">F1[38]=1</span>.</li>
                    <li>UCI vacio: fuerza <span class="font-mono text-slate-200">0</span>.</li>
                    <li>Registro medico vacio: consulta Fox.</li>
                    <li>Fecha de egreso: si Fox no trae egreso usable, copia la misma fecha/hora de ingreso del FURIPS.</li>
                    <li><span class="font-mono text-slate-200">R501</span> en diagnostico principal de ingreso se reemplaza por <span class="font-mono text-slate-200">R509</span>.</li>
                </ul>
            </div>
            <div class="glass rounded-2xl p-5 border border-rose-500/20 space-y-3">
                <p class="text-xs font-semibold uppercase tracking-[0.18em] text-rose-300">Condiciones de prueba</p>
                <ul class="space-y-2 text-sm text-slate-300 list-disc list-inside">
                    <li>El ZIP y el Consolidado deben corresponder al mismo cargue.</li>
                    <li>Los motivos no soportados se reportan como omitidos; no se inventan cambios.</li>
                    <li>El resultado correcto siempre se valida descargando el ZIP corregido y el reporte Previ del mismo job.</li>
                </ul>
            </div>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-amber-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-amber-300" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1M8 12l4 4m0 0l4-4m-4 4V4"/></svg></div><div><h3 class="text-sm font-semibold text-white">ZIP de FURIPS</h3><p class="text-xs text-slate-500">Requerido · lote masivo</p></div></div>
                <div id="dz-previ-zip" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-previ-zip').click()" ondragover="dragOver(event,'dz-previ-zip')" ondragleave="dragLeave('dz-previ-zip')" ondrop="dropFile(event,'dz-previ-zip','file-previ-zip')"><svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg><p id="label-previ-zip" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.zip</p></div>
                <input id="file-previ-zip" type="file" accept=".zip" class="hidden" onchange="onFileSelectedPrevi(this, 'dz-previ-zip', 'label-previ-zip')"/>
            </div>

            <div class="glass rounded-2xl p-5 space-y-3">
                <div class="flex items-center gap-2 mb-1"><div class="w-8 h-8 rounded-lg bg-rose-600/20 flex items-center justify-center"><svg class="w-4 h-4 text-rose-300" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg></div><div><h3 class="text-sm font-semibold text-white">Consolidado (Excel o CSV)</h3><p class="text-xs text-rose-300">Requerido · .xlsx, .xls, .csv, .txt</p></div></div>
                <div id="dz-previ-csv" class="drop-zone rounded-xl p-6 text-center cursor-pointer" onclick="document.getElementById('file-previ-csv').click()" ondragover="dragOver(event,'dz-previ-csv')" ondragleave="dragLeave('dz-previ-csv')" ondrop="dropFile(event,'dz-previ-csv','file-previ-csv')"><svg class="w-8 h-8 text-slate-500 mx-auto mb-2" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"/></svg><p id="label-previ-csv" class="text-xs text-slate-500">Arrastra o haz clic</p><p class="text-xs text-slate-600 mt-1">.xlsx, .xls, .csv</p></div>
                <input id="file-previ-csv" type="file" accept=".csv,.txt,.xlsx,.xls" class="hidden" onchange="onFileSelectedPrevi(this, 'dz-previ-csv', 'label-previ-csv')"/>
            </div>
        </div>

        <div class="glass rounded-2xl p-5 mt-4 space-y-4 border border-amber-500/20">
            <div class="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
                <div>
                    <h3 class="text-sm font-semibold text-white">Normalizacion quirurgica aplicada por Previ</h3>
                    <p class="text-xs text-slate-400 mt-1 max-w-3xl">Si el Consolidado reporta un CUPS quirurgico invalido en <span class="font-mono text-slate-200">(40)</span> o <span class="font-mono text-slate-200">(41)</span>, el motor normaliza el bloque quirurgico dejando vacios <span class="font-mono text-slate-200">F1[37]</span>, <span class="font-mono text-slate-200">F1[39]</span> y <span class="font-mono text-slate-200">F1[40]</span>, y fija <span class="font-mono text-slate-200">F1[38]</span> en <span class="font-mono text-slate-200">1</span>. Conserva UCI y dias UCI.</p>
                </div>
                <div id="previ-ready-hint" class="text-xs font-semibold tracking-[0.16em] uppercase text-rose-300">Carga ZIP + Consolidado</div>
            </div>

            <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
                <div class="rounded-2xl border border-rose-500/20 bg-rose-950/20 p-4 space-y-2">
                    <p class="text-xs font-semibold uppercase tracking-[0.18em] text-rose-300">Antes del ajuste</p>
                    <p class="text-xs text-slate-400">Ejemplo bloqueado por plataforma:</p>
                    <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-3 font-mono text-xs text-rose-100 break-all">...,0,883522,1,883522,883522,0,0,CC</div>
                </div>
                <div class="rounded-2xl border border-emerald-500/20 bg-emerald-950/20 p-4 space-y-2">
                    <p class="text-xs font-semibold uppercase tracking-[0.18em] text-emerald-300">Despues del ajuste</p>
                    <p class="text-xs text-slate-400">Patron esperado cuando el mismo CUPS invalido se repite:</p>
                    <div class="rounded-xl bg-slate-950/70 border border-slate-800 px-3 py-3 font-mono text-xs text-emerald-100 break-all">...,0,,1,,,0,0,CC</div>
                </div>
            </div>

            <ul class="space-y-2 text-sm text-slate-300 list-disc list-inside">
                <li>Corrige CUPS quirurgico invalido dejando el tramo quirurgico en el patron <span class="font-mono text-slate-200">...,0,,1,,,0,0,CC</span>.</li>
                <li>Corrige servicio UCI vacio o no permitido forzando <span class="font-mono text-slate-200">0</span> en el indicador de UCI.</li>
                <li>Completa registro medico desde Fox y rellena fecha/hora de egreso sin invertir una fecha ya valida del FURIPS.</li>
                <li>Cuando el motivo sea diagnostico principal de ingreso <span class="font-mono text-slate-200">R501</span>, lo reemplaza por <span class="font-mono text-slate-200">R509</span>.</li>
                <li>Reporta y omite los motivos todavia no soportados automaticamente.</li>
            </ul>
        </div>

        <div class="flex justify-center mt-6"><button id="btn-previ" onclick="iniciarPrevi()" disabled class="btn-primary disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-3 px-8 py-4 rounded-2xl text-white font-bold text-base shadow-xl transition-all" style="background: linear-gradient(135deg, #d97706, #c2410c);">Procesar Furips Previ</button></div>

        <div id="section-previ-console" class="hidden fade-in mt-6"><div class="glass rounded-2xl overflow-hidden"><div class="px-5 py-3 border-b border-slate-800 flex items-center justify-between"><div class="flex items-center gap-3"><div class="flex gap-1.5"><span class="w-3 h-3 rounded-full bg-red-500/70"></span><span class="w-3 h-3 rounded-full bg-yellow-500/70"></span><span class="w-3 h-3 rounded-full bg-green-500/70"></span></div><span class="text-xs font-medium text-slate-400 font-mono">Furips Previ · Log en tiempo real</span></div><div id="previ-console-badge" class="flex items-center gap-1.5 text-xs text-amber-300 font-medium"><span id="previ-running-dot" class="w-2 h-2 rounded-full bg-amber-300 pulse-ring"></span>Corrigiendo...</div></div><div id="previ-console-log" class="console p-5 h-80 overflow-y-auto space-y-0.5"></div></div></div>

        <div id="section-previ-results" class="hidden fade-in mt-6"><div class="glass rounded-2xl p-6 space-y-6"><div class="flex items-center gap-3"><div class="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center"><svg class="w-6 h-6 text-amber-300" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg></div><div><h3 class="text-lg font-bold text-white">Furips Previ completado</h3><p id="previ-result-sub" class="text-xs text-slate-400"></p></div></div><div id="previ-stats-grid" class="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3"></div><div id="previ-supported-rules" class="rounded-2xl border border-slate-800 bg-slate-950/40 p-4 space-y-3 hidden"><div><p class="text-xs font-semibold uppercase tracking-[0.18em] text-amber-300">Reglas confirmadas por el backend</p><p class="text-xs text-slate-500 mt-1">Este bloque sale del resultado real del job para que puedas contrastar la prueba con el motor activo.</p></div><ul id="previ-supported-rules-list" class="space-y-2 text-sm text-slate-300 list-disc list-inside"></ul></div><div class="flex flex-wrap gap-3"><button id="btn-dl-previ-zip" onclick="descargarPrevi('furips_previ_zip')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-amber-600 hover:bg-amber-500 text-white font-semibold text-sm transition-all shadow-lg">Descargar ZIP corregido</button><button id="btn-dl-previ-report" onclick="descargarPrevi('previ_report')" class="flex items-center gap-2 px-5 py-3 rounded-xl bg-rose-600 hover:bg-rose-500 text-white font-semibold text-sm transition-all shadow-lg">Descargar reporte Previ</button><button onclick="resetearPrevi()" class="flex items-center gap-2 px-5 py-3 rounded-xl glass hover:bg-slate-700 text-slate-300 font-semibold text-sm transition-all">Nuevo lote</button></div></div></div>
    </div>

    <section class="grid grid-cols-1 xl:grid-cols-[1.1fr,0.9fr] gap-6">
        <div class="glass rounded-2xl p-6">
            <h2 class="text-xl font-bold text-white">Endpoints disponibles</h2>
            <div class="mt-4 overflow-x-auto">
                <table class="w-full text-sm text-left">
                    <thead class="text-xs uppercase tracking-[0.18em] text-slate-400"><tr><th class="pb-3 pr-4">Metodo</th><th class="pb-3 pr-4">Ruta</th><th class="pb-3">Uso</th></tr></thead>
                    <tbody>
                        @foreach ($apiEndpoints as $endpoint)
                            <tr class="border-t border-slate-800/80"><td class="py-3 pr-4 text-cyan-200 font-mono">{{ $endpoint['method'] }}</td><td class="py-3 pr-4"><a class="text-slate-200 hover:text-white" href="{{ $apiBaseUrl . preg_replace('#^/api#', '', $endpoint['path']) }}">{{ $endpoint['path'] }}</a></td><td class="py-3 text-slate-400">{{ $endpoint['description'] }}</td></tr>
                        @endforeach
                    </tbody>
                </table>
            </div>
        </div>
        <div class="glass rounded-2xl p-6">
            <h2 class="text-xl font-bold text-white">Que falta de la migracion</h2>
            <p class="mt-2 text-sm text-slate-400">La capa HTTP ya opera desde Laravel. Lo pendiente esta concentrado y visible aqui.</p>
            <ul class="mt-4 space-y-3 text-sm text-slate-300 list-disc list-inside">
                @foreach ($remainingMigrationItems as $item)
                    <li>{{ $item }}</li>
                @endforeach
            </ul>
        </div>
    </section>
</main>

<div id="toast" class="fixed bottom-6 right-6 z-50 hidden"><div id="toast-inner" class="px-4 py-3 rounded-xl glass text-sm font-medium shadow-2xl flex items-center gap-2 fade-in"></div></div>

<script>
    const API_BASE_URL = @json($apiBaseUrl);

    let currentJobId = null;
    let sseSource = null;
    let uploadedFiles = { furips1: false, furips2: false, excel: false, pdf: false };
    let reacondicionadoOk = false;
    let duracionReacond = null;
    let progressLogSeen = new Set();
    let valJobId = null;
    let valSseSource = null;
    let valUploaded = { furips1: false, furips2: false, pdf: false };
    let validationLogSeen = new Set();
    let previJobId = null;
    let previSseSource = null;
    let previUploaded = { zip: false, csv: false };
    let previLogSeen = new Set();

    function invalidarJobActual() {
        if (!currentJobId) return;
        currentJobId = null;
        reacondicionadoOk = false;
        duracionReacond = null;
        document.getElementById('reac-downloads').classList.add('hidden');
        document.getElementById('section-results').classList.add('hidden');
        resetearBtn();
    }

    function obtenerFacturasObjetivo() {
        const raw = document.getElementById('facturas-objetivo')?.value || '';
        const tokens = raw.split(/[\r\n\t,;]+/);
        const unicas = [];
        const vistas = new Set();
        tokens.forEach(token => {
            const factura = token.trim().toUpperCase();
            if (!factura || vistas.has(factura)) return;
            vistas.add(factura);
            unicas.push(factura);
        });
        return unicas;
    }

    function actualizarResumenFacturasObjetivo() {
        const resumen = document.getElementById('facturas-objetivo-resumen');
        if (!resumen) return;
        invalidarJobActual();
        const raw = document.getElementById('facturas-objetivo')?.value || '';
        const filas = raw.split(/[\r\n]+/).map(v => v.trim()).filter(Boolean).length;
        const unicas = obtenerFacturasObjetivo().length;
        if (!unicas) {
            resumen.textContent = 'Sin filtro dirigido';
            resumen.className = 'text-xs text-cyan-300 font-medium text-right';
            return;
        }
        resumen.textContent = `${filas} fila(s) pegadas · ${unicas} factura(s) unica(s)`;
        resumen.className = 'text-xs text-emerald-300 font-medium text-right';
    }

    function dragOver(e, dzId) { e.preventDefault(); document.getElementById(dzId).classList.add('dragover'); }
    function dragLeave(dzId) { document.getElementById(dzId).classList.remove('dragover'); }
    function dropFile(e, dzId, inputId) {
        e.preventDefault(); dragLeave(dzId);
        const input = document.getElementById(inputId);
        const dt = new DataTransfer();
        if (input.multiple) {
            for (let f of e.dataTransfer.files) dt.items.add(f);
        } else if (e.dataTransfer.files[0]) {
            dt.items.add(e.dataTransfer.files[0]);
        }
        input.files = dt.files;
        input.dispatchEvent(new Event('change'));
    }

    function onFileSelected(input, dzId, labelId) {
        if (!input.files.length) return;
        invalidarJobActual();
        const files = input.files;
        const dz = document.getElementById(dzId);
        const lbl = document.getElementById(labelId);
        dz.classList.add('has-file');
        lbl.textContent = files.length > 1 ? `${files.length} archivos seleccionados` : files[0].name;
        lbl.classList.remove('text-slate-500');
        lbl.classList.add('text-emerald-400', 'font-medium');
        if (dzId === 'dz-furips1') uploadedFiles.furips1 = true;
        if (dzId === 'dz-furips2') uploadedFiles.furips2 = true;
        if (dzId === 'dz-excel') uploadedFiles.excel = true;
        if (dzId === 'dz-pdf') uploadedFiles.pdf = true;
        checkReadyToProcess();
    }

    function checkReadyToProcess() {
        const ready = uploadedFiles.furips1 && uploadedFiles.furips2 && uploadedFiles.excel;
        document.getElementById('btn-reacondicionar').disabled = !ready;
    }

    async function testDB() {
        const btn = document.getElementById('btn-test-db');
        const status = document.getElementById('db-status');
        btn.disabled = true;
        btn.textContent = 'Probando...';
        try {
            const res = await fetch(`${API_BASE_URL}/test-db`);
            const data = await res.json();
            const dot = status.querySelector('span:first-child');
            const lbl = status.querySelector('span:last-child');
            const tablas = Array.isArray(data.tablas) ? data.tablas : (Array.isArray(data.tables) ? data.tables : []);
            const mensaje = data.mensaje || data.message || 'Error de conexion';
            if (data.ok) {
                dot.className = 'w-2 h-2 rounded-full bg-emerald-400';
                lbl.className = 'text-emerald-400';
                lbl.textContent = `BD conectada (${tablas.length} tablas)`;
                toast('Conexion exitosa a la base de datos 441', 'success');
            } else {
                dot.className = 'w-2 h-2 rounded-full bg-red-400';
                lbl.className = 'text-red-400';
                lbl.textContent = 'Error de conexion';
                toast(mensaje, 'error');
            }
        } catch (e) {
            toast('Error al contactar el servidor: ' + e.message, 'error');
        }
        btn.disabled = false;
        btn.textContent = 'Probar BD';
    }

    async function _subirArchivosSiNoExisteJob() {
        if (currentJobId) return true;
        const formData = new FormData();
        formData.append('furips1', document.getElementById('file-furips1').files[0]);
        formData.append('furips2', document.getElementById('file-furips2').files[0]);
        formData.append('excel', document.getElementById('file-excel').files[0]);
        const facturasObjetivo = obtenerFacturasObjetivo();
        if (facturasObjetivo.length) formData.append('facturas_objetivo', facturasObjetivo.join('\n'));
        const pdfFiles = document.getElementById('file-pdf').files;
        for (let i = 0; i < pdfFiles.length; i++) formData.append('facturas_pdf[]', pdfFiles[i]);
        let uploadRes;
        try {
            const res = await fetch(`${API_BASE_URL}/upload`, {
                method: 'POST',
                headers: { 'Accept': 'application/json' },
                body: formData
            });
            uploadRes = await res.json();
            if (!res.ok) {
                let errorMsg = uploadRes.message || uploadRes.error || 'Error al subir archivos';
                if (uploadRes.errors) {
                    errorMsg += ': ' + Object.values(uploadRes.errors).flat().join(', ');
                }
                mostrarError(errorMsg);
                return false;
            }
        } catch (e) {
            mostrarError('Error al subir los archivos: ' + e.message);
            return false;
        }
        currentJobId = uploadRes.job_id;
        const filtroMsg = uploadRes.facturas_objetivo_count ? ` · filtro dirigido: ${uploadRes.facturas_objetivo_count} factura(s)` : '';
        toast(`Archivos subidos (job ${currentJobId})${filtroMsg}`, 'success');
        return true;
    }

    async function iniciarReacondicionamiento() {
        const btnReac = document.getElementById('btn-reacondicionar');
        const btnAud = document.getElementById('btn-auditar');
        btnReac.disabled = true; btnAud.disabled = true; btnReac.textContent = 'Reacondicionando...';
        const okSubida = await _subirArchivosSiNoExisteJob();
        if (!okSubida) { resetearBtn(); return; }
        document.getElementById('section-console').classList.remove('hidden');
        document.getElementById('section-results').classList.add('hidden');
        document.getElementById('section-error').classList.add('hidden');
        document.getElementById('console-log').innerHTML = '';
        progressLogSeen = new Set();
        setStep(2);
        const res = await fetch(`${API_BASE_URL}/reacondicionar/${currentJobId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ facturas_objetivo: obtenerFacturasObjetivo() }),
        });
        const data = await res.json();
        if (!data.ok) { mostrarError(data.error || 'Error al iniciar reacondicionamiento'); resetearBtn(); return; }
        if (data.mensaje) toast(data.mensaje, 'info');
        escucharProgreso(currentJobId, 'reacond');
    }

    async function iniciarAuditoria() {
        if (!currentJobId || !reacondicionadoOk) { mostrarError('Primero debes completar el reacondicionamiento'); return; }
        document.getElementById('reac-downloads').classList.add('hidden');
        document.getElementById('section-results').classList.add('hidden');
        document.getElementById('section-error').classList.add('hidden');
        document.getElementById('section-console').classList.remove('hidden');
        const btnAud = document.getElementById('btn-auditar');
        btnAud.disabled = true; btnAud.textContent = 'Auditando...';
        const badge = document.getElementById('console-badge');
        if (badge) badge.innerHTML = `<span id="running-dot" class="w-2 h-2 rounded-full bg-blue-400 pulse-ring"></span>Auditando + post-auditoria...`;
        const procRes = await fetch(`${API_BASE_URL}/process/${currentJobId}`, { method: 'POST' });
        const procData = await procRes.json();
        if (!procData.ok) { mostrarError(procData.error || 'Error al iniciar auditoria'); resetearBtn(); return; }
        if (procData.mensaje) toast(procData.mensaje, 'info');
        escucharProgreso(currentJobId, 'audit');
    }

    function escucharProgreso(jobId, etapa) {
        if (sseSource) sseSource.close();
        sseSource = new EventSource(`${API_BASE_URL}/progress/${jobId}`);
        const consoleEl = document.getElementById('console-log');
        sseSource.onmessage = function(e) {
            const data = JSON.parse(e.data);
            if (data.mensaje) {
                const logKey = `${data.ts || ''}|${data.nivel || 'INFO'}|${data.mensaje}`;
                if (!progressLogSeen.has(logKey)) {
                    progressLogSeen.add(logKey);
                    const div = document.createElement('div'); div.className = `log-${data.nivel || 'INFO'}`; div.textContent = data.mensaje; consoleEl.appendChild(div); consoleEl.scrollTop = consoleEl.scrollHeight;
                }
            }
            if (data.done) {
                sseSource.close();
                if (data.timeout) { mostrarError('La conexion de progreso expiro por inactividad.'); resetearBtn(); return; }
                if (etapa === 'reacond' && data.status === 'reacondicionado') {
                    reacondicionadoOk = true; duracionReacond = data.result?.duracion_humana || null; setStep(3); toast(`Reacondicionamiento terminado.${duracionReacond ? ' Tiempo: ' + duracionReacond + '.' : ''}`, 'success'); document.getElementById('btn-auditar').disabled = false; document.getElementById('reac-downloads').classList.remove('hidden');
                } else if (etapa === 'audit' && data.status === 'completed' && data.result) {
                    setTimeout(() => { setStep(4); mostrarResultados(data.result); }, 300);
                } else if (data.status === 'error') {
                    mostrarError(data.error || 'El proceso termino con errores');
                }
                const dot = document.getElementById('running-dot');
                const badge = document.getElementById('console-badge');
                if (dot) { dot.classList.remove('pulse-ring'); dot.classList.add('bg-emerald-400'); }
                if (badge) badge.innerHTML = `<span class="w-2 h-2 rounded-full bg-emerald-400"></span>Finalizado`;
                resetearBtn();
            }
        };
        sseSource.onerror = function() { sseSource.close(); agregarLog('Conexion SSE interrumpida', 'ADVERTENCIA'); };
    }

    function agregarLog(msg, nivel = 'INFO') {
        const div = document.createElement('div'); div.className = `log-${nivel}`; div.textContent = msg; const el = document.getElementById('console-log'); el.appendChild(div); el.scrollTop = el.scrollHeight;
    }

    function mostrarResultados(result) {
        document.getElementById('section-results').classList.remove('hidden');
        document.getElementById('section-error').classList.add('hidden');
        const stats = result.resumen || {};
        const grid = document.getElementById('stats-grid');
        grid.innerHTML = '';
        const facturas = stats.facturas_procesadas || 0;
        const glosas = stats.glosas_analizadas || 0;
        const fallos = stats.errores_validacion !== undefined ? Number(stats.errores_validacion || 0) : Number(stats.glosas_fallidas || 0);
        const exitos = stats.glosas_exitosas !== undefined ? Number(stats.glosas_exitosas || 0) : Math.max(0, Number(glosas || 0) - Number(fallos || 0));
        const duracionAuditoria = result.duracion_humana_auditoria || result.duracion_humana || stats.duracion_humana || '-';
        const duracionReac = duracionReacond || '-';
        const items = [
            { label: 'Facturas', value: facturas, icon: 'F' },
            { label: 'Glosas', value: glosas, icon: 'G' },
            { label: 'Exitos', value: exitos, icon: 'OK' },
            { label: 'Fallos', value: fallos, icon: 'ER' },
            { label: 'Dur. reacond.', value: duracionReac, icon: 'R' },
            { label: 'Dur. auditoria', value: duracionAuditoria, icon: 'A' },
        ];
        items.forEach(item => {
            grid.innerHTML += `<div class="stat-card rounded-xl p-4 border border-slate-700/50"><p class="text-xs mb-2 text-cyan-300 font-semibold uppercase tracking-[0.16em]">${item.icon}</p><p class="text-2xl font-bold text-white">${item.value}</p><p class="text-xs text-slate-400 font-medium">${item.label}</p></div>`;
        });
        toast(`Auditoria completada. Tiempo: ${duracionAuditoria}`, 'success');
    }

    function mostrarError(msg) {
        document.getElementById('section-error').classList.remove('hidden');
        document.getElementById('section-results').classList.add('hidden');
        document.getElementById('error-msg').textContent = msg;
        toast(msg.slice(0, 120), 'error');
    }

    function _nombreDescargaDesdeHeaders(headers, fallback) {
        const contentDisposition = headers.get('Content-Disposition') || '';
        const utf8Match = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i);
        if (utf8Match && utf8Match[1]) return decodeURIComponent(utf8Match[1]);
        const basicMatch = contentDisposition.match(/filename="?([^";]+)"?/i);
        if (basicMatch && basicMatch[1]) return basicMatch[1];
        return fallback;
    }

    async function descargar(tipo) {
        if (!currentJobId) { toast('No hay un proceso disponible para descargar.', 'error'); return; }
        try {
            const response = await fetch(`${API_BASE_URL}/download/${currentJobId}/${tipo}`);
            if (!response.ok) {
                let mensaje = 'No fue posible descargar el archivo.';
                const contentType = response.headers.get('Content-Type') || '';
                if (contentType.includes('application/json')) { const data = await response.json(); mensaje = data.error || mensaje; }
                else { const texto = await response.text(); if (texto) mensaje = texto; }
                throw new Error(mensaje);
            }
            const blob = await response.blob();
            const nombre = _nombreDescargaDesdeHeaders(response.headers, `${tipo}_${currentJobId}`);
            const url = window.URL.createObjectURL(blob);
            const anchor = document.createElement('a'); anchor.href = url; anchor.download = nombre; document.body.appendChild(anchor); anchor.click(); anchor.remove(); window.URL.revokeObjectURL(url);
        } catch (error) {
            toast(error.message || 'No fue posible descargar el archivo.', 'error');
        }
    }

    function setStep(n) {
        for (let i = 1; i <= 4; i++) {
            const el = document.getElementById(`step-${i}`); el.classList.remove('step-active', 'step-done');
            const circle = el.querySelector('.step-circle'); circle.classList.remove('text-white', 'text-slate-400');
            if (i < n) { el.classList.add('step-done'); circle.innerHTML = '✓'; circle.classList.add('text-white'); }
            else if (i === n) { el.classList.add('step-active'); circle.innerHTML = String(i); circle.classList.add('text-white'); }
            else { circle.innerHTML = String(i); circle.classList.add('text-slate-400'); }
        }
    }

    function resetearBtn() {
        const btnReac = document.getElementById('btn-reacondicionar');
        const btnAud = document.getElementById('btn-auditar');
        btnReac.disabled = !(uploadedFiles.furips1 && uploadedFiles.furips2 && uploadedFiles.excel);
        btnReac.textContent = 'Reacondicionar';
        btnAud.disabled = !reacondicionadoOk;
        btnAud.textContent = 'Comenzar Auditoria';
    }

    function resetearUI() {
        currentJobId = null; reacondicionadoOk = false; duracionReacond = null; uploadedFiles = { furips1: false, furips2: false, excel: false, pdf: false };
        document.getElementById('facturas-objetivo').value = ''; actualizarResumenFacturasObjetivo();
        ['furips1','furips2','excel','pdf'].forEach(k => {
            const input = document.getElementById(`file-${k}`); if (input) input.value = '';
            const dz = document.getElementById(`dz-${k}`); if (dz) dz.classList.remove('has-file','dragover');
            const lbl = document.getElementById(`label-${k}`); if (lbl) { lbl.textContent = 'Arrastra o haz clic'; lbl.className = 'text-xs text-slate-500'; }
        });
        document.getElementById('section-console').classList.add('hidden'); document.getElementById('section-results').classList.add('hidden'); document.getElementById('section-error').classList.add('hidden'); document.getElementById('reac-downloads').classList.add('hidden'); document.getElementById('console-log').innerHTML = ''; document.getElementById('console-badge').innerHTML = `<span id="running-dot" class="w-2 h-2 rounded-full bg-blue-400 pulse-ring"></span>Procesando...`; setStep(1); resetearBtn(); document.getElementById('btn-auditar').disabled = true;
    }

    function toast(msg, tipo = 'info') {
        const el = document.getElementById('toast');
        const inner = document.getElementById('toast-inner');
        inner.textContent = msg;
        inner.className = `px-4 py-3 rounded-xl text-sm font-medium shadow-2xl flex items-center gap-2 fade-in glass ${tipo === 'error' ? 'border border-red-500/30 text-red-300' : tipo === 'success' ? 'border border-emerald-500/30 text-emerald-300' : 'text-slate-300'}`;
        el.classList.remove('hidden');
        setTimeout(() => el.classList.add('hidden'), 4000);
    }

    function switchTab(tab) {
        const btnAud = document.getElementById('tab-auditoria-btn');
        const btnVal = document.getElementById('tab-validador-btn');
        const btnPrevi = document.getElementById('tab-previ-btn');
        const divAud = document.getElementById('tab-auditoria');
        const divVal = document.getElementById('tab-validador');
        const divPrevi = document.getElementById('tab-previ');
        if (tab === 'auditoria') {
            btnAud.className = 'px-4 py-1.5 rounded-lg bg-blue-600 text-white text-sm font-medium transition-all';
            btnVal.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            btnPrevi.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            divAud.classList.remove('hidden'); divVal.classList.add('hidden'); divPrevi.classList.add('hidden');
        } else if (tab === 'validador') {
            btnVal.className = 'px-4 py-1.5 rounded-lg bg-emerald-600 text-white text-sm font-medium transition-all';
            btnAud.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            btnPrevi.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            divAud.classList.add('hidden'); divVal.classList.remove('hidden'); divPrevi.classList.add('hidden');
        } else {
            btnPrevi.className = 'px-4 py-1.5 rounded-lg bg-amber-600 text-white text-sm font-medium transition-all';
            btnAud.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            btnVal.className = 'px-4 py-1.5 rounded-lg glass text-slate-300 hover:text-white text-sm font-medium transition-all';
            divAud.classList.add('hidden'); divVal.classList.add('hidden'); divPrevi.classList.remove('hidden');
        }
    }

    function onFileSelectedPrevi(input, dzId, labelId) {
        if (!input.files.length) return;
        const dz = document.getElementById(dzId);
        const lbl = document.getElementById(labelId);
        dz.classList.add('has-file');
        lbl.textContent = input.files.length > 1 ? input.files.length + ' archivos seleccionados' : input.files[0].name;
        lbl.classList.remove('text-slate-500'); lbl.classList.add('text-emerald-400', 'font-medium');
        if (dzId === 'dz-previ-zip') previUploaded.zip = true;
        if (dzId === 'dz-previ-csv') previUploaded.csv = true;
        actualizarEstadoPrevi();
    }

    function actualizarEstadoPrevi() {
        const ready = previUploaded.zip && previUploaded.csv;
        const btn = document.getElementById('btn-previ');
        const hint = document.getElementById('previ-ready-hint');
        if (btn) btn.disabled = !ready;
        if (hint) {
            hint.textContent = ready ? 'Lote listo para procesar' : 'Carga ZIP + Consolidado';
            hint.className = ready
                ? 'text-xs font-semibold tracking-[0.16em] uppercase text-emerald-300'
                : 'text-xs font-semibold tracking-[0.16em] uppercase text-rose-300';
        }
    }

    async function iniciarPrevi() {
        const btn = document.getElementById('btn-previ'); btn.disabled = true; btn.textContent = 'Procesando...';
        const zipFile = document.getElementById('file-previ-zip').files[0];
        const csvFile = document.getElementById('file-previ-csv').files[0];
        if (!zipFile) {
            toast('Debes subir el ZIP del lote antes de procesar Furips Previ.', 'error');
            resetearBtnPrevi();
            return;
        }
        if (!csvFile) {
            toast('Debes subir el Consolidado (.xlsx o .csv) del mismo cargue antes de procesar Furips Previ.', 'error');
            resetearBtnPrevi();
            return;
        }
        resetearEstadoVisualPreviEnProceso();
        const formData = new FormData();
        formData.append('furips_zip', zipFile);
        formData.append('consolidado_csv', csvFile);
        let uploadRes;
        try {
            const res = await fetch(`${API_BASE_URL}/previ`, { method: 'POST', body: formData });
            uploadRes = await res.json();
        } catch (e) { toast('Error al iniciar Furips Previ: ' + e.message, 'error'); resetearBtnPrevi(); return; }
        if (!uploadRes.ok) { toast(uploadRes.error || 'Error al iniciar Furips Previ', 'error'); resetearBtnPrevi(); return; }
        previJobId = uploadRes.job_id;
        document.getElementById('section-previ-console').classList.remove('hidden'); document.getElementById('section-previ-results').classList.add('hidden'); document.getElementById('previ-console-log').innerHTML = ''; previLogSeen = new Set();
        if (uploadRes.mensaje) toast(uploadRes.mensaje, 'info');
        escucharProgresoPrevi(previJobId);
    }

    function escucharProgresoPrevi(jobId) {
        if (previSseSource) previSseSource.close();
        previSseSource = new EventSource(`${API_BASE_URL}/progress/${jobId}`);
        const consoleEl = document.getElementById('previ-console-log');
        previSseSource.onmessage = function(e) {
            const data = JSON.parse(e.data);
            if (data.mensaje) {
                const logKey = `${data.ts || ''}|${data.nivel || 'INFO'}|${data.mensaje}`;
                if (!previLogSeen.has(logKey)) {
                    previLogSeen.add(logKey);
                    const div = document.createElement('div'); div.className = 'log-' + (data.nivel || 'INFO'); div.textContent = data.mensaje; consoleEl.appendChild(div); consoleEl.scrollTop = consoleEl.scrollHeight;
                }
            }
            if (data.done) {
                previSseSource.close();
                if (data.status === 'completed' && data.result) mostrarResultadosPrevi(data.result);
                else if (data.status === 'error') toast('Error: ' + (data.error || 'Furips Previ fallo'), 'error');
                const dot = document.getElementById('previ-running-dot'); const badge = document.getElementById('previ-console-badge');
                if (dot) { dot.classList.remove('pulse-ring'); dot.classList.add('bg-emerald-400'); }
                if (badge) badge.innerHTML = '<span class="w-2 h-2 rounded-full bg-emerald-400"></span>Finalizado';
                resetearBtnPrevi();
            }
        };
        previSseSource.onerror = function() {
            if (previSseSource) previSseSource.close();
        };
    }

    function mostrarResultadosPrevi(result) {
        document.getElementById('section-previ-results').classList.remove('hidden');
        document.getElementById('previ-result-sub').textContent = result.duracion_humana ? 'Procesado en ' + result.duracion_humana + ' con ZIP y Consolidado del mismo job.' : 'Lote procesado con archivos del mismo job.';
        const grid = document.getElementById('previ-stats-grid'); grid.innerHTML = '';
        const items = [
            { label: 'Facturas en ZIP', value: result.facturas_en_zip || 0, icon: 'ZIP' },
            { label: 'Facturas en Consolidado', value: result.facturas_con_glosa_en_csv || 0, icon: 'DOC' },
            { label: 'Facturas corregidas', value: result.facturas_corregidas || 0, icon: 'FIX' },
            { label: 'Motivos corregidos', value: result.motivos_corregidos || 0, icon: 'OK' },
            { label: 'Motivos omitidos', value: result.motivos_omitidos || 0, icon: 'OM' },
            { label: 'Fuente Consolidado', value: result.fuente_consolidado || '-', icon: 'SRC' },
        ];
        items.forEach(item => { grid.innerHTML += `<div class="stat-card rounded-xl p-4 border border-slate-700/50"><p class="text-xs mb-2 text-amber-300 font-semibold uppercase tracking-[0.16em]">${item.icon}</p><p class="text-2xl font-bold text-white">${item.value}</p><p class="text-xs text-slate-400 font-medium">${item.label}</p></div>`; });
        const rulesWrap = document.getElementById('previ-supported-rules');
        const rulesList = document.getElementById('previ-supported-rules-list');
        if (rulesWrap && rulesList) {
            const supported = Array.isArray(result.motivos_soportados) ? result.motivos_soportados : [];
            rulesList.innerHTML = '';
            if (supported.length > 0) {
                supported.forEach(rule => {
                    const li = document.createElement('li');
                    li.textContent = rule;
                    rulesList.appendChild(li);
                });
                rulesWrap.classList.remove('hidden');
            } else {
                rulesWrap.classList.add('hidden');
            }
        }
        toast('Furips Previ completado', 'success');
    }

    function resetearEstadoVisualPreviEnProceso() {
        const dot = document.getElementById('previ-running-dot');
        const badge = document.getElementById('previ-console-badge');
        const rulesWrap = document.getElementById('previ-supported-rules');
        const rulesList = document.getElementById('previ-supported-rules-list');
        if (dot) {
            dot.className = 'w-2 h-2 rounded-full bg-amber-300 pulse-ring';
        }
        if (badge) {
            badge.innerHTML = '<span id="previ-running-dot" class="w-2 h-2 rounded-full bg-amber-300 pulse-ring"></span>Corrigiendo...';
        }
        if (rulesList) rulesList.innerHTML = '';
        if (rulesWrap) rulesWrap.classList.add('hidden');
    }

    async function descargarPrevi(tipo) {
        if (!previJobId) { toast('No hay lote Furips Previ disponible', 'error'); return; }
        try {
            const response = await fetch(`${API_BASE_URL}/download/${previJobId}/${tipo}`);
            if (!response.ok) throw new Error('No fue posible descargar el archivo.');
            const blob = await response.blob(); const nombre = _nombreDescargaDesdeHeaders(response.headers, tipo + '_' + previJobId); const url = window.URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = nombre; document.body.appendChild(a); a.click(); a.remove(); window.URL.revokeObjectURL(url);
        } catch (e) { toast('Error al descargar Furips Previ: ' + e.message, 'error'); }
    }

    function resetearBtnPrevi() {
        const btn = document.getElementById('btn-previ');
        if (btn) btn.textContent = 'Procesar Furips Previ';
        actualizarEstadoPrevi();
    }

    function resetearPrevi() {
        if (previSseSource) {
            previSseSource.close();
            previSseSource = null;
        }
        previJobId = null; previUploaded = { zip: false, csv: false };
        ['zip','csv'].forEach(k => {
            const el = document.getElementById('file-previ-' + k); if (el) el.value = '';
            const dz = document.getElementById('dz-previ-' + k); if (dz) dz.classList.remove('has-file','dragover');
            const lbl = document.getElementById('label-previ-' + k); if (lbl) { lbl.textContent = 'Arrastra o haz clic'; lbl.className = 'text-xs text-slate-500'; }
        });
        document.getElementById('section-previ-console').classList.add('hidden'); document.getElementById('section-previ-results').classList.add('hidden'); document.getElementById('previ-console-log').innerHTML = ''; resetearEstadoVisualPreviEnProceso(); resetearBtnPrevi(); document.getElementById('btn-previ').disabled = true;
    }

    function onFileSelectedVal(input, dzId, labelId) {
        if (!input.files.length) return;
        const dz = document.getElementById(dzId);
        const lbl = document.getElementById(labelId);
        dz.classList.add('has-file');
        lbl.textContent = input.files.length > 1 ? input.files.length + ' archivos seleccionados' : input.files[0].name;
        lbl.classList.remove('text-slate-500'); lbl.classList.add('text-emerald-400', 'font-medium');
        if (dzId === 'dz-val-furips1') valUploaded.furips1 = true;
        if (dzId === 'dz-val-furips2') valUploaded.furips2 = true;
        if (dzId === 'dz-val-pdf') valUploaded.pdf = true;
        document.getElementById('btn-validar').disabled = !(valUploaded.furips1 && valUploaded.furips2);
    }

    async function iniciarValidacion() {
        const btn = document.getElementById('btn-validar'); btn.disabled = true; btn.textContent = 'Validando...';
        const formData = new FormData();
        formData.append('furips1', document.getElementById('file-val-furips1').files[0]);
        formData.append('furips2', document.getElementById('file-val-furips2').files[0]);
        const pdfFiles = document.getElementById('file-val-pdf').files;
        for (let i = 0; i < pdfFiles.length; i++) formData.append('facturas_pdf[]', pdfFiles[i]);
        let uploadRes;
        try {
            const res = await fetch(`${API_BASE_URL}/validar`, { method: 'POST', body: formData });
            uploadRes = await res.json();
        } catch (e) { toast('Error al subir archivos: ' + e.message, 'error'); resetearBtnValidador(); return; }
        if (!uploadRes.ok) { toast(uploadRes.error || 'Error al iniciar validacion', 'error'); resetearBtnValidador(); return; }
        valJobId = uploadRes.job_id;
        document.getElementById('section-val-console').classList.remove('hidden'); document.getElementById('section-val-results').classList.add('hidden'); document.getElementById('val-console-log').innerHTML = ''; validationLogSeen = new Set();
        if (uploadRes.mensaje) toast(uploadRes.mensaje, 'info');
        escucharProgresoValidador(valJobId);
    }

    function escucharProgresoValidador(jobId) {
        if (valSseSource) valSseSource.close();
        valSseSource = new EventSource(`${API_BASE_URL}/progress/${jobId}`);
        const consoleEl = document.getElementById('val-console-log');
        valSseSource.onmessage = function(e) {
            const data = JSON.parse(e.data);
            if (data.mensaje) {
                const logKey = `${data.ts || ''}|${data.nivel || 'INFO'}|${data.mensaje}`;
                if (!validationLogSeen.has(logKey)) {
                    validationLogSeen.add(logKey);
                    const div = document.createElement('div'); div.className = 'log-' + (data.nivel || 'INFO'); div.textContent = data.mensaje; consoleEl.appendChild(div); consoleEl.scrollTop = consoleEl.scrollHeight;
                }
            }
            if (data.done) {
                valSseSource.close();
                if (data.status === 'validated' && data.result) mostrarResultadosValidacion(data.result);
                else if (data.status === 'error') toast('Error: ' + (data.error || 'Validacion fallida'), 'error');
                const dot = document.getElementById('val-running-dot'); const badge = document.getElementById('val-console-badge');
                if (dot) { dot.classList.remove('pulse-ring'); dot.classList.add('bg-emerald-400'); }
                if (badge) badge.innerHTML = '<span class="w-2 h-2 rounded-full bg-emerald-400"></span>Finalizado';
                resetearBtnValidador();
            }
        };
    }

    function mostrarResultadosValidacion(result) {
        document.getElementById('section-val-results').classList.remove('hidden');
        const errors = result.errors || 0; const warnings = result.warnings || 0;
        const icon = document.getElementById('val-result-icon'); const title = document.getElementById('val-result-title'); const sub = document.getElementById('val-result-sub');
        if (errors > 0) { icon.className = 'w-10 h-10 rounded-xl bg-red-500/20 flex items-center justify-center'; icon.innerHTML = '<svg class="w-6 h-6 text-red-400" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>'; title.textContent = 'Se encontraron ' + errors + ' error(es)'; title.className = 'text-lg font-bold text-red-400'; }
        else if (warnings > 0) { title.textContent = 'Validacion con ' + warnings + ' advertencia(s)'; title.className = 'text-lg font-bold text-amber-400'; }
        else { title.textContent = 'Validacion Exitosa'; title.className = 'text-lg font-bold text-emerald-400'; }
        sub.textContent = result.duracion_humana ? 'Completada en ' + result.duracion_humana : '';
        const grid = document.getElementById('val-stats-grid'); grid.innerHTML = '';
        const items = [
            { label: 'Errores', value: errors, icon: 'ER' },
            { label: 'Advertencias', value: warnings, icon: 'AD' },
            { label: 'Hallazgos', value: result.total_rules_executed || 0, icon: 'HL' },
            { label: 'Duracion', value: result.duracion_humana || '-', icon: 'TM' },
        ];
        items.forEach(item => { grid.innerHTML += `<div class="stat-card rounded-xl p-4 border border-slate-700/50"><p class="text-xs mb-2 text-emerald-300 font-semibold uppercase tracking-[0.16em]">${item.icon}</p><p class="text-2xl font-bold text-white">${item.value}</p><p class="text-xs text-slate-400 font-medium">${item.label}</p></div>`; });
        const tbody = document.getElementById('val-findings-tbody'); tbody.innerHTML = '';
        const findings = result.findings || [];
        for (const f of findings.slice(0, 100)) {
            const sevColor = f.severity === 'ERROR' ? 'text-red-400 bg-red-500/10' : (f.severity === 'ADVERTENCIA' ? 'text-amber-400 bg-amber-500/10' : 'text-slate-400 bg-slate-500/10');
            tbody.innerHTML += '<tr class="border-b border-slate-700/30"><td class="px-3 py-2"><span class="px-2 py-0.5 rounded text-xs font-medium ' + sevColor + '">' + f.severity + '</span></td><td class="px-3 py-2 text-slate-300 font-mono text-xs">' + (f.rule_id || '') + '</td><td class="px-3 py-2 text-slate-400 text-xs">' + (f.factura || '-') + '</td><td class="px-3 py-2 text-slate-500 text-xs">' + (f.linea || '-') + '</td><td class="px-3 py-2 text-slate-400 text-xs">' + (f.campo || '-') + '</td><td class="px-3 py-2 text-slate-300 text-xs">' + (f.mensaje || '').substring(0, 150) + '</td></tr>';
        }
        if (findings.length > 100) tbody.innerHTML += '<tr><td colspan="6" class="px-3 py-2 text-slate-500 text-xs text-center">... y ' + (findings.length - 100) + ' hallazgos mas</td></tr>';
    }

    async function descargarReporteValidacion() {
        if (!valJobId) { toast('No hay validacion disponible', 'error'); return; }
        try {
            const response = await fetch(`${API_BASE_URL}/download/${valJobId}/validation_report`);
            if (!response.ok) throw new Error('Error al descargar');
            const blob = await response.blob(); const url = window.URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = 'reporte_validacion_' + valJobId + '.csv'; document.body.appendChild(a); a.click(); a.remove(); window.URL.revokeObjectURL(url);
        } catch (e) { toast('Error al descargar reporte: ' + e.message, 'error'); }
    }

    function resetearBtnValidador() {
        const btn = document.getElementById('btn-validar'); btn.disabled = !(valUploaded.furips1 && valUploaded.furips2); btn.textContent = 'Validar Planos';
    }

    function resetearValidador() {
        valJobId = null; valUploaded = { furips1: false, furips2: false, pdf: false };
        ['furips1','furips2','pdf'].forEach(k => {
            const el = document.getElementById('file-val-' + k); if (el) el.value = '';
            const dz = document.getElementById('dz-val-' + k); if (dz) dz.classList.remove('has-file','dragover');
            const lbl = document.getElementById('label-val-' + k); if (lbl) { lbl.textContent = 'Arrastra o haz clic'; lbl.className = 'text-xs text-slate-500'; }
        });
        document.getElementById('section-val-console').classList.add('hidden'); document.getElementById('section-val-results').classList.add('hidden'); document.getElementById('val-console-log').innerHTML = ''; resetearBtnValidador(); document.getElementById('btn-validar').disabled = true;
    }

    document.addEventListener('DOMContentLoaded', () => {
        if (window.location.hash === '#previ') {
            switchTab('previ');
        } else if (window.location.hash === '#validador') {
            switchTab('validador');
        }
        document.getElementById('facturas-objetivo')?.addEventListener('input', actualizarResumenFacturasObjetivo);
        actualizarResumenFacturasObjetivo();
        testDB();
    });
</script>
</body>
</html>