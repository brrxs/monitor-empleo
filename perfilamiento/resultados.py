# Perfilamiento: escribe perfilamiento/local/personas.html, para comparar los modelos de personas, y comunas.html, con todos los resultados comunales.
# Lee lo que dejan modelos.py, tipologia.py e importancia.py, y los límites comunales de chilemapas. No estima nada.
import json, math, os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from construir import LOCAL, bajar
from inspeccion import NOMBRES, PAGINA
from tipologia import JSON as TIPOLOGIA, TIPOS

ETIQUETAS = {**NOMBRES, **TIPOS, 'dos_o_mas': 'dos o más', 'menores_6': 'niños menores de 6 años en el hogar', 'ocupados_en_hogar': 'ocupados en el hogar', 'tipo_comuna': 'tipo de comuna', 'parentesco': 'parentesco con el proveedor',
             'separado_divorciado_viudo': 'separado, divorciado o viudo', 'renuncia_otra': 'otra renuncia', 'cierre_o_fin_cuenta_propia': 'cierre o fin de cuenta propia', 'canal_curriculum': 'busca por currículum',
             'canal_empleadores': 'busca con empleadores', 'canal_contactos': 'busca por contactos', 'canal_avisos': 'busca por avisos', 'nacionalidad_chilena': 'nacionalidad chilena'}
MODELOS, IMPORTANCIA = (os.path.join(LOCAL, a) for a in ('modelos.json', 'importancia.json'))
MAPA = 'https://raw.githubusercontent.com/pachadotdev/chilemapas/3642507f91e6dba74382c7e480411f86e0c4c0a9/data_topojson/comunas/r{:02d}.topojson'
ALTO, K = 1000, math.cos(math.radians(38))  # alto del mapa en unidades propias; la longitud se acorta según la latitud media
NORTE, SUR, OESTE = -17.4, -56.1, -76.6
ESCALA = ALTO / (NORTE - SUR)
SANTIAGO = (-70.87, -33.30, -70.44, -33.68)  # recuadro ampliado: oeste, norte, este, sur
ISLAS = {'05201': (-76.0, -27.1, 4), '05104': (-76.0, -33.6, 4)}  # Isla de Pascua y Juan Fernández se acercan al continente y se amplían

def simplificar(p, tol):
    # Douglas-Peucker. Se aplica a cada tramo de límite, que las comunas vecinas comparten
    if len(p) < 3: return p
    usa, pila = np.zeros(len(p), bool), [(0, len(p) - 1)]; usa[[0, -1]] = True
    while pila:
        a, b = pila.pop()
        if b - a < 2: continue
        d, q = p[b] - p[a], p[a + 1:b] - p[a]; largo = math.hypot(*d)
        lejos = abs(d[0] * q[:, 1] - d[1] * q[:, 0]) / largo if largo else np.hypot(q[:, 0], q[:, 1])
        i = int(lejos.argmax())
        if lejos[i] > tol: usa[a + 1 + i] = True; pila += [(a, a + 1 + i), (a + 1 + i, b)]
    return p[usa]

def area(p): return abs(np.dot(p[:, 0], np.roll(p[:, 1], 1)) - np.dot(p[:, 1], np.roll(p[:, 0], 1))) / 2

def trazar(anillos, tol, minima):
    # anillos: listas de tramos. Conserva siempre el mayor, aunque la comuna sea muy pequeña
    fino = [np.concatenate(a) for a in anillos]; mayor = max(range(len(fino)), key=lambda i: area(fino[i])); sale = ''
    for i, a in enumerate(anillos):
        p = np.concatenate([simplificar(t, tol) for t in a])
        if area(p) < minima:
            if i != mayor: continue
            p = simplificar(fino[i], tol / 20)
        p = p.round(1); p = p[np.r_[True, (np.diff(p, axis=0) != 0).any(1)]]
        sale += 'M' + 'L'.join(f'{x:g} {y:g}' for x, y in p) + 'Z'
    return sale

def mapa():
    with ThreadPoolExecutor(8) as p: rutas = [os.path.join(LOCAL, x[0]) for x in p.map(lambda r: bajar(f'mapa_r{r:02d}.topojson', MAPA.format(r)), range(1, 17))]
    sale, (o, n, e, s) = {}, SANTIAGO; zoom = 200 / ((e - o) * K)
    for ruta in rutas:
        with open(ruta, encoding='utf-8') as a: t = json.load(a)
        arcos = [np.array(x, float) for x in t['arcs']]
        for g in next(iter(t['objects'].values()))['geometries']:
            cod = g['properties']['codigo_comuna']
            poligonos = [g['arcs']] if g['type'] == 'Polygon' else g['arcs']
            anillos = [[arcos[i] if i >= 0 else arcos[~i][::-1] for i in a] for p in poligonos for a in p]
            if cod in ISLAS:
                x, y, amplia = ISLAS[cod]; mayor = max(anillos, key=lambda a: area(np.concatenate(a))); c = np.concatenate(mayor).mean(0)
                anillos = [[(z - c) * amplia + (x, y) for z in mayor]]
            else: anillos = [a for a in anillos if a[0][0, 0] > OESTE]  # sin las islas lejanas que pertenecen a comunas del continente
            d = trazar([[np.column_stack([(z[:, 0] - OESTE) * K, NORTE - z[:, 1]]) * ESCALA for z in a] for a in anillos], .6, 3)
            x = np.concatenate([z for a in anillos for z in a]); dentro = cod.startswith('13') and (x[:, 0] > o).any() and (x[:, 0] < e).any() and (x[:, 1] < n).any() and (x[:, 1] > s).any()
            sale[cod] = [d, trazar([[np.column_stack([(z[:, 0] - o) * K, n - z[:, 1]]) * zoom for z in a] for a in anillos], .5, 1) if dentro else '']
    return {'comunas': sale, 'ancho': round((-66.3 - OESTE) * K * ESCALA), 'alto': ALTO, 'rmAncho': 200, 'rmAlto': round((n - s) * zoom)}

ESTILO = PAGINA[PAGINA.index('<style>') + 7:PAGINA.index('</style>')] + '''
:root{--n2:#ef9a9a;--n1:#f8d0d0;--n0:#efefef;--p1:#cce3fd;--p2:#84b9f3;--suave:#9dc8f7}
@media (prefers-color-scheme:dark){:root{--n2:#a83436;--n1:#6b2a2b;--n0:#383838;--p1:#0e3d7e;--p2:#1b64be;--suave:#1757ac}}
.d0{background:var(--n2)}.d1{background:var(--n1)}.d2{background:var(--n0)}.d3{background:var(--p1)}.d4{background:var(--p2)}
.calor td small{display:block;font-size:11px;line-height:1.1}.calor td{min-width:64px}.calor .tot{background:none}.calor th[scope=rowgroup]{text-align:left;padding-top:12px;position:sticky;left:0}
.calor thead th{white-space:normal;max-width:130px;vertical-align:bottom;line-height:1.25}.calor th[scope=row]{white-space:normal;max-width:280px;min-width:130px}
.barra fieldset .et{font-size:13px;color:var(--tinta2);align-self:center;border:0;background:none;padding:0 2px 0 0}.barra fieldset span:not(.et){padding:5px 11px}
[hidden]{display:none!important}
section>h3:first-of-type{margin-top:12px}
.medidas{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:20px 28px;margin:10px 0}
.medidas h4,.multi h4,.fichas h4{font-size:14px;margin:0}.medidas .nota,.multi .nota{margin:0 0 4px;font-size:13px}
.fichas{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,250px),1fr));gap:14px;margin:12px 0}
.fichas>div{border-top:3px solid var(--serie);padding:8px 0 0}.fichas ul{margin:6px 0 0;padding:0;list-style:none;font-size:14px}.fichas li{padding:2px 0}
svg text.v{fill:var(--tinta);font-size:13px;font-weight:600;stroke:var(--sup);stroke-width:4px;paint-order:stroke}.medidas svg{overflow:hidden}
#tMedidas thead th,#tSoluciones thead th,#tLista thead th{white-space:normal;max-width:105px;vertical-align:bottom;line-height:1.25}
.fija svg{width:auto;max-width:none}
tr.elegida>*{background:var(--sombra);font-weight:600}
.mapas{display:flex;flex-wrap:wrap;align-items:flex-end;gap:24px 26px;margin:12px 0}.mapas>div{width:138px}.mapas svg{margin-top:6px}.mapas path{stroke:var(--sup);stroke-width:.7;vector-effect:non-scaling-stroke;fill:var(--eje)}
.mapas path.si{fill:var(--serie)}.mapas path.no{fill:var(--suave)}.mapas path:hover{stroke:var(--tinta);stroke-width:1.5}.mapas svg.rm{overflow:hidden;border:1px solid var(--eje);border-radius:4px}
.controles{display:flex;flex-wrap:wrap;gap:8px 18px;margin:10px 0}input[type=search]{font:inherit;font-size:15px;padding:5px 8px;border:1px solid var(--eje);border-radius:6px;background:var(--sup);color:var(--tinta)}
input:focus-visible{outline:2px solid var(--serie);outline-offset:2px}
.alta{max-height:480px;overflow:auto}.alta thead th{position:sticky;top:0;background:var(--sup);z-index:1}.alta thead button{font:inherit;font-weight:600;color:inherit;background:none;border:0;padding:0;cursor:pointer;text-align:inherit}
.b0{background:var(--p2);fill:var(--p2)}.b1{background:var(--p1);fill:var(--p1)}.b2{background:var(--n0);fill:var(--n0)}.b3{background:var(--n1);fill:var(--n1)}.b4{background:var(--n2);fill:var(--n2)}
.nada{background:var(--sup);fill:var(--sup)}.clave i.nada{border:1px dashed var(--tinta2)}.clave i.borde{border:2px solid var(--tinta)}
.territorio{display:grid;grid-template-columns:minmax(170px,230px) minmax(0,1fr);gap:28px;margin:14px 0}.santiago{max-width:380px}.junto h3:first-child{margin-top:0}
.territorio path{stroke:var(--eje);stroke-width:.6;vector-effect:non-scaling-stroke;cursor:pointer}.territorio path.marca{stroke:var(--tinta);stroke-width:1.3}.territorio path.sel{stroke:var(--serie2);stroke-width:3}.territorio path:hover{stroke:var(--tinta);stroke-width:2}
.territorio svg.rm{overflow:hidden;border:1px solid var(--eje);border-radius:4px}#ficha h4{font-size:16px;margin:0}
#gNube circle{stroke:var(--sup);stroke-width:1}#gNube circle.otra{fill:var(--eje)}#gNube circle.b0{fill:var(--serie)}#gNube circle.b4{fill:var(--fuerte)}#gNube circle.sel{stroke:var(--tinta);stroke-width:2.5}#gNube svg{cursor:pointer}.clave i.p.b0{background:var(--serie)}.clave i.p.b4{background:var(--fuerte)}
:root{--fuerte:#c8393b}@media (prefers-color-scheme:dark){:root{--fuerte:#eb6263}}
.ir{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;text-align:left;text-decoration:underline;text-decoration-color:var(--eje);text-underline-offset:3px}.ir:hover{text-decoration-color:currentColor}
.barra+section{margin-top:0}main .barra>div{padding:0}#fichas{grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:24px}
#gTasas{grid-template-columns:repeat(auto-fill,minmax(min(100%,390px),1fr))}#gTasas>div{overflow-x:auto}#tPruebas thead th,#tTasas thead th,#tImp thead th,#tConsecuencias thead th{white-space:normal;max-width:120px;vertical-align:bottom;line-height:1.25}#tEjes th:last-child{text-align:left}
.lee{margin:0 0 12px;padding-left:20px;max-width:80ch;font-size:15px}.lee li{margin:4px 0}.largo{display:block;white-space:normal;text-align:left;min-width:280px}
@media (max-width:700px){.territorio{grid-template-columns:minmax(0,1fr)}.pais{max-width:190px}}
'''

COMUN = r'''
// red redondea los medios exactos al par, igual que Python, para que las páginas coincidan con los informes
const $=id=>document.getElementById(id), nom=s=>D.nombres[s]||String(s).replaceAll('_',' '), red=(x,d)=>{const y=x*10**d;return Math.abs(y%1)==.5?2*Math.round(y/2)/10**d:+x.toFixed(d)}, f=(x,d=0)=>x==null?'–':(red(x,d)||0).toLocaleString('es-CL',{minimumFractionDigits:d,maximumFractionDigits:d,useGrouping:'always'});
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])), may=s=>s[0].toUpperCase()+s.slice(1), sg=(x,d=0)=>(+x.toFixed(d)>0?'+':'')+f(x,d), suma=a=>a.reduce((x,y)=>x+y,0);
const paso=(x,c)=>c.filter(k=>x>=k).length, elegido=n=>document.querySelector(`[name=${n}]:checked`)?.value;
const tablaDe=(cab,filas,marca=-1)=>'<table><thead><tr>'+cab.map((c,k)=>`<th scope="col"${k?'':' class="izq"'}>${esc(c)}</th>`).join('')+'</tr></thead><tbody>'+filas.map((q,i)=>`<tr${i==marca?' class="elegida"':''}><th scope="row">${esc(q[0])}</th>${q.slice(1).map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
const clave=(clases,textos)=>'<div class="clave">'+textos.map((t,k)=>`<span><i class="${clases}${k}"></i>${t}</span>`).join('')+'</div>';
const tramos=(c,fm)=>['menos de '+fm(c[0]),...c.slice(1).map((x,k)=>fm(c[k])+' a '+fm(x)),fm(c.at(-1))+' o más'];
const CD=[-20,-7,7,20], claveDif=(u,c=CD)=>clave('d',[`${f(-c[0],c[0]%1?1:0)} ${u} o más bajo el total`,'algo menor','parecido al total','algo mayor',`${f(c[3],c[3]%1?1:0)} ${u} o más sobre el total`]);
function radios(id,nombre,titulo,ops,sel,al){
  $(id).innerHTML=(titulo?`<span class="et">${titulo}</span>`:'')+ops.map(([v,t])=>`<label><input type="radio" name="${nombre}" value="${v}"${String(v)==String(sel)?' checked':''}><span>${esc(t)}</span></label>`).join('');
  $(id).querySelectorAll('input').forEach(r=>r.onchange=()=>al(r.value));
}
function marcas(a,b,n=3){const p=(b-a||1)/n, e=10**Math.floor(Math.log10(p)), u=[1,2,2.5,5,10].find(k=>k*e>=p-1e-12)*e, r=[];for(let v=Math.floor(a/u+1e-9)*u;v<b+u-1e-9;v+=u)r.push(+v.toFixed(10));return r}
// Líneas por número de clases o tipos. series: [{x:[],y:[],lo,hi,gris,nombre}]; sel: x elegido; refs: [[texto,valor]]
function porNumero({titulo,nota,series,xs,sel,d=0,u='',refs=[],techo,uno}){
  const W=320,H=170,L=44,R=14,B=142,A=12, vs=[...series.flatMap(s=>[...s.y,...(s.lo||[]),...(s.hi||[])]),...refs.map(r=>r[1])].filter(v=>v!=null), mn=Math.min(...vs), mx=techo||Math.max(...vs), m=marcas(mn<-.05*mx?mn:0,mx), a=m[0], b=m.at(-1), dm=m.some(v=>Math.abs(v*10-Math.round(v*10))>1e-6)?2:m.some(v=>v%1)?1:0;
  const x=k=>L+12+(xs.indexOf(k))*(W-L-R-24)/(xs.length-1||1), y=v=>B-(v-a)/(b-a)*(B-A), P=series.at(-1), i=P.x.indexOf(sel), txt=k=>series.map(s=>{const j=s.x.indexOf(k);return j<0||s.y[j]==null?'':(s.nombre?s.nombre+': ':'')+f(s.y[j],d)+u+(s.lo?` (${f(s.lo[j],d)} a ${f(s.hi[j],d)})`:'')}).filter(Boolean).reverse().join(' · ');
  return `<div><h4>${esc(titulo)}</h4><p class="nota">${esc(nota)}</p><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(titulo)}">${m.map(v=>`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--${v==0?'eje':'linea'})"/><text x="${L-6}" y="${y(v)+4}" text-anchor="end">${f(v,dm)}</text>`).join('')}${xs.map(k=>`<text x="${x(k)}" y="${H-10}" text-anchor="middle"${k==sel?' style="font-weight:700;fill:var(--tinta)"':''}>${k}</text>`).join('')}
${sel?`<line x1="${x(sel)}" x2="${x(sel)}" y1="${A}" y2="${B}" stroke="var(--eje)"/>`:''}${refs.map(([t,v])=>`<line x1="${L}" x2="${W-R}" y1="${y(v)}" y2="${y(v)}" stroke="var(--tinta2)" stroke-width="1.5" stroke-dasharray="6 4"/><text x="${L+4}" y="${y(v)-5}">${esc(t)}: ${f(v,d)}${u}</text>`).join('')}
${series.map(s=>{const p=s.x.map((k,j)=>[k,s.y[j],j]).filter(q=>q[1]!=null), c=s.gris?'var(--eje)':'var(--serie)';return (s.lo?p.map(([k,,j])=>`<line x1="${x(k)}" x2="${x(k)}" y1="${y(s.lo[j])}" y2="${y(s.hi[j])}" stroke="${c}" stroke-width="2"/>`).join(''):'')+`<polyline fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round" points="${p.map(([k,v])=>x(k)+','+y(v)).join(' ')}"/>`+(s.gris?'':p.map(([k,v])=>`<circle cx="${x(k)}" cy="${y(v)}" r="${k==sel?5.5:4}" fill="${c}" stroke="var(--sup)" stroke-width="2"/>`).join(''))}).join('')}
${i>=0&&P.y[i]!=null?`<text x="${x(sel)+(xs.indexOf(sel)>xs.length*.6?-9:9)}" y="${Math.max(A+4,y(P.hi?P.hi[i]:P.y[i])-8)}" text-anchor="${xs.indexOf(sel)>xs.length*.6?'end':'start'}" class="v">${f(P.y[i],d)}${u}</text>`:''}
${xs.map(k=>`<rect x="${x(k)-(W-L-R)/xs.length/2}" y="0" width="${(W-L-R)/xs.length}" height="${H}" fill="transparent" data-g="${k} ${k==1?uno[0]:uno[1]}. ${esc(txt(k)||'sin dato')}"/>`).join('')}</svg></div>`;
}
// Puntos con margen de error. grupos: [[título,[[fila,[[valor,error],...]]]]]; una columna por clase o tipo. Con signo, el eje admite valores negativos
function puntos(grupos,cols,refs,{u='%',d=0,ancho=250,cab=36,signo}={}){
  const C=Math.max(104,Math.min(220,(1090-ancho)/cols.length)), F=21, filas=grupos.reduce((s,g)=>s+g[1].length+(g[0]?1:0),0), H=filas*F+cab+34, tope=Math.max(...grupos.flatMap(g=>g[1].flatMap(r=>r[1].map(v=>v?v[0]+(v[1]||0):0)))), m=marcas(signo?Math.min(0,...grupos.flatMap(g=>g[1].flatMap(r=>r[1].map(v=>v?v[0]-(v[1]||0):0)))):0,Math.min(100,tope)).filter(v=>v<=100), x=(c,v)=>ancho+c*C+8+(v-m[0])/(m.at(-1)-m[0])*(C-24), n0=m[0]; let y=cab+8, s='';
  const W=ancho+C*cols.length;
  cols.forEach((c,k)=>{const q=c.lastIndexOf(' '), p=c.includes(' · ')?c.split(' · '):c.length*6.8>C&&q>0?[c.slice(0,q),c.slice(q+1)]:[c];s+=`<text x="${x(k,n0)}" y="12" style="fill:var(--tinta);font-size:12px;font-weight:600">${esc(p[0])}</text><text x="${x(k,n0)}" y="27"${c.includes(' · ')?'':' style="fill:var(--tinta);font-size:12px;font-weight:600"'}>${esc(p[1]&&p[1].length*5.6>C?p[1].slice(0,Math.floor(C/5.6)-1)+'…':p[1]||'')}</text>`+m.map(v=>`<line x1="${x(k,v)}" x2="${x(k,v)}" y1="${cab}" y2="${H-24}" stroke="var(--${v?'linea':'eje'})"/><text x="${x(k,v)}" y="${H-8}" text-anchor="middle">${signo?f(v,v%1?1:0):v}${v==m.at(-1)?u:''}</text>`).join('')+(refs?`<line x1="${x(k,refs[k])}" x2="${x(k,refs[k])}" y1="${cab}" y2="${H-24}" stroke="var(--tinta2)" stroke-width="1.5" stroke-dasharray="6 4"/>`:'')});
  for(const [t,fs] of grupos){if(t)s+=`<text x="0" y="${y+14}" style="fill:var(--tinta);font-size:13px;font-weight:600">${esc(may(t))}</text>`,y+=F;for(const [n,v] of fs){s+=`<text x="12" y="${y+14}" style="fill:var(--tinta);font-size:13px">${esc(n)}</text>`+v.map((q,k)=>{if(!q)return `<text x="${x(k,n0)+4}" y="${y+14}">sin dato</text>`;const [a,e]=q,l=v=>x(k,Math.max(n0,Math.min(m.at(-1),v)));return (e==null?'':`<line x1="${l(a-e)}" x2="${l(a+e)}" y1="${y+10}" y2="${y+10}" stroke="var(--serie)" stroke-width="2"/>`)+`<circle cx="${l(a)}" cy="${y+10}" r="4.5" fill="var(--serie)" stroke="var(--sup)" stroke-width="1.5"/><rect x="${x(k,n0)-6}" y="${y}" width="${C-4}" height="${F}" fill="transparent" data-g="${esc(cols[k])}. ${esc(t?may(t)+', '+n:n)}: ${(signo?sg:f)(a,d)}${u}${e==null?'':' ± '+f(e,d)}"/>`}).join('');y+=F}}
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Valores con margen de error; los mismos datos están en la tabla">${s}</svg>`;
}
function globo(e,t){const g=$('globo');g.textContent=t;g.hidden=false;const w=g.offsetWidth;g.style.left=Math.max(4,Math.min(innerWidth-w-4,e.clientX+12))+'px';g.style.top=Math.max(4,e.clientY-36)+'px'}
document.addEventListener('pointerover',e=>{const c=e.target.closest?.('[data-g]');if(c)globo(e,c.dataset.g);else $('globo').hidden=true});
document.addEventListener('scroll',()=>{$('globo').hidden=true},true);
'''

def pagina(archivo, titulo, cuerpo, guion, datos):
    d = json.dumps({**datos, 'nombres': ETIQUETAS}, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    t = f'<!DOCTYPE html>\n<html lang="es">\n<head>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{titulo}</title>\n<style>{ESTILO}</style>\n</head>\n<body>\n{cuerpo}\n<div id="globo" hidden></div>\n<script>\nconst D={d};\n{COMUN}{guion}</script>\n</body>\n</html>\n'
    with open(os.path.join(LOCAL, archivo), 'w', encoding='utf-8', newline='\n') as h: h.write(t)
    print('Página:', os.path.join(LOCAL, archivo), f'{len(t.encode()) / 1e6:.1f} MB')

PERSONAS = r'''<header><div>
<h1>Modelos de personas sin trabajo</h1>
<p>Permite revisar si cada solución alternativa ajusta bien y si sus clases tienen sentido. Cifras ponderadas de la ENE, de enero de 2025 a septiembre de 2026. Los márgenes de error son de 95%.</p>
</div></header>
<div class="barra"><div>
<fieldset id="rGrupo" aria-label="Grupo"></fieldset><fieldset id="rConjunto" aria-label="Indicadores"></fieldset><fieldset id="rClases" aria-label="Número de clases"></fieldset>
</div></div>
<main>
<div id="desocupados">
<section><h2>Comparar alternativas</h2>
<p id="pConjunto"></p>
<h3>¿Ajusta?</h3><div class="medidas" id="mAjuste"></div>
<h3>¿Separa bien a las personas?</h3><div class="medidas" id="mSepara"></div>
<h3>¿Es estable y distingue trayectorias?</h3><div class="medidas" id="mEstable"></div>
<h3>Todas las medidas</h3><div class="rueda" id="tMedidas" tabindex="0" role="region" aria-label="Medidas de cada alternativa"></div>
<p class="nota" style="margin-top:8px">La fila destacada es la solución elegida arriba. La certeza, el acuerdo y las diferencias solo se calcularon para las soluciones que se pueden elegir. El BIC supone casos independientes, y aquí hay personas entrevistadas más de una vez. No sirve para comparar entre los dos conjuntos de indicadores.</p></section>
<section><h2 id="hClases"></h2>
<h3>Qué distingue a cada clase</h3><p class="nota">Las tres respuestas que más se alejan del total de desocupados, en puntos.</p><div class="fichas" id="fichas"></div>
<h3>Perfil completo</h3><p class="nota">Porcentaje de cada clase que da la respuesta. El color muestra la diferencia con el total, en puntos.</p><div class="rueda" id="tPerfil" tabindex="0" role="region" aria-label="Perfil de las clases"></div>
<h3>¿Hay clases casi iguales?</h3><p class="nota" id="nParecido"></p><div class="dos" id="parecido"></div></section>
<section><h2>Problemas de ajuste de esta solución</h2>
<div class="dos"><div><h3>Asociación que las clases no explican</h3><p class="nota">V de Cramér restante de cada par de indicadores. Bajo 0,05 casi no queda asociación.</p><div class="rueda" id="tResiduos" tabindex="0" role="region" aria-label="Asociación restante"></div></div>
<div><h3>Certeza de la asignación</h3><p class="nota">Probabilidad media de pertenecer a la clase más probable, y personas que llegan a 80% o más.</p><div class="rueda" id="tCerteza" tabindex="0" role="region" aria-label="Certeza por clase"></div></div></div>
<h3>Qué pasa al cambiar los datos</h3><p class="nota">Acuerdo es el porcentaje de personas que queda en la misma clase al volver a estimar. Las demás columnas muestran la mayor diferencia en una respuesta de cada clase, en puntos.</p><div class="rueda" id="tRobustez" tabindex="0" role="region" aria-label="Robustez"></div></section>
<section><h2>Relación con otra alternativa</h2>
<p>Cómo se reparten las clases de la otra solución entre las de la elegida arriba. Reparte a cada persona según sus probabilidades, por lo que incluso dos soluciones muy parecidas se ven algo mezcladas.</p>
<label>Comparar con <select id="otra"></select></label><div class="rueda" id="tCruce" tabindex="0" role="region" aria-label="Cruce entre soluciones" style="margin-top:12px"></div></section>
</div>
<div id="potencial" hidden><section><h2>Razones para no buscar trabajo</h2>
<p>En la fuerza de trabajo potencial no se estimaron clases, así que no hay alternativas que comparar. Los perfiles son las razones que da cada persona.</p>
<div class="rueda fija" id="gRazones" tabindex="0" role="region" aria-label="Tamaño de cada razón"></div>
<h3>Perfil de cada razón</h3><p class="nota">Porcentaje de cada grupo que da la respuesta. El color muestra la diferencia con el total, en puntos.</p><div class="rueda" id="tPerfilPot" tabindex="0" role="region" aria-label="Perfil de las razones"></div></section></div>
<section><h2>Quién pertenece a cada grupo</h2>
<p>Porcentaje esperado en cada grupo si todos tuvieran esa característica y conservaran las demás. La línea punteada es el tamaño del grupo. Son asociaciones, no efectos causales.</p>
<div class="rueda fija" id="gQuien" tabindex="0" role="region" aria-label="Características asociadas"></div>
<details><summary>Ver como tabla</summary><div class="rueda" id="tQuien" tabindex="0"></div></details></section>
<section><h2>Tamaño por trimestre</h2><p>Porcentaje de personas en cada grupo. La franja es el margen de error.</p><div class="multi" id="gTrim"></div>
<details><summary>Ver como tabla</summary><div class="rueda" id="tTrim" tabindex="0"></div></details></section>
</main>'''

GUION_PERSONAS = r'''
const NOMBRE={'0-3':['recién salidos de un empleo','larga duración o retorno','estudiantes']}, CV=[.03,.05,.1,.2,.3], CT=[10,25,50,70,85], TRAY=['tiempo_sin_trabajo','motivo_salida','estudia','jornada_buscada'], CORTO=['trayectoria','trayectoria y búsqueda'];
let grupo='desocupados', c=0, k=D.conjuntos[0].elegida, otra='1-6';
const S=()=>D.conjuntos[c], alt=()=>S().alt[k], clases=(id=c+'-'+k,n=k)=>[...Array(+n).keys()].map(i=>`Clase ${i+1}`+(NOMBRE[id]?' · '+NOMBRE[id][i]:'')), por=v=>v.map(q=>q.map(x=>[100*x[0],100*x[1]]));
// Diferencia media entre dos perfiles: mitad de la suma de diferencias de cada indicador, en puntos
const dist=(a,ind,i,j)=>suma(ind.map(v=>50*suma(a.perfil[v].map(r=>Math.abs(r[i][0]-r[j][0])))))/ind.length;
const pares=n=>[...Array(n).keys()].flatMap(j=>[...Array(j).keys()].map(i=>[i,j]));
const minima=(a,ind)=>pares(a.tam.length).map(([i,j])=>[dist(a,ind,i,j),i,j]).sort((x,y)=>x[0]-y[0])[0];
const acuerdo=a=>Math.min(...Object.values(a.var).map(v=>v.acuerdo));
function perfil(id,p,total,cats,cols,orden){
  $(id).innerHTML='<table class="calor"><thead><tr><th></th>'+cols.map(t=>`<th scope="col">${esc(t)}</th>`).join('')+'<th scope="col">Total</th></tr></thead><tbody>'+orden.map(v=>{const filas=cats[v].map((q,j)=>[q,j]).filter(([q])=>q!='no');
    return (filas.length>1?`<tr><th scope="rowgroup" colspan="${cols.length+2}">${esc(may(nom(v)))}</th></tr>`:'')+filas.map(([q,j])=>`<tr><th scope="row">${esc(filas.length>1?nom(q):may(nom(v)))}</th>`+p[v][j].map((z,g)=>{const [a,e]=Array.isArray(z)?z:[z],dif=100*(a-total[v][j]);return `<td class="d${paso(dif,CD)}" data-g="${esc(cols[g])}: ${f(100*a)}%, ${sg(dif)} puntos respecto del total">${f(100*a)}${e==null?'':`<small>± ${f(100*e)}</small>`}</td>`}).join('')+`<td class="tot">${f(100*total[v][j])}</td></tr>`).join('')}).join('')+'</tbody></table>'+claveDif('puntos');
}
function comparar(){
  const s=S(), xs=s.sel.map(r=>r.k), m=s.sel.map((r,i)=>i?r.cv.map((v,j)=>1000*(v-s.sel[i-1].cv[j])):null), A=xs.map(q=>s.alt[q]), base={xs,sel:k,uno:['clase','clases']}, bic=Math.min(...s.sel.map(r=>r.bic));
  const v={mejora:m.map(q=>q&&suma(q)/q.length),res:s.sel.map(r=>Math.max(...r.res.map(q=>q[2]))),cer:A.map(a=>a?100*a.certezaTotal[0]:null),ac:A.map(a=>a?acuerdo(a):null),min:A.map(a=>a?minima(a,TRAY)[0]:null)}, uno=(titulo,nota,y,o={})=>porNumero({titulo,nota,series:[{x:xs,y,...o.s}],...base,...o});
  $('pConjunto').textContent=c?'Usa los ocho indicadores: trayectoria laboral y canales de búsqueda. Se estimaron de una a ocho clases y se pueden examinar de dos a siete.':'Usa solo la trayectoria laboral: tiempo sin trabajo, motivo de salida, estudio y jornada buscada. Se estimaron de una a seis clases y se pueden examinar de dos a cinco.';
  $('mAjuste').innerHTML=uno('Mejora al sumar una clase','Más alto es mejor; cerca de cero, la clase nueva no aporta. Aumento de la verosimilitud media por mil, en datos no usados para estimar.',v.mejora,{d:1,s:{lo:m.map(q=>q&&Math.min(...q)),hi:m.map(q=>q&&Math.max(...q))}})+uno('BIC, diferencia con el mejor','Más bajo es mejor. Es solo una referencia.',s.sel.map(r=>r.bic-bic))+uno('Mayor asociación sin explicar (V)','Más bajo es mejor.',v.res,{d:2});
  $('mSepara').innerHTML=uno('Certeza media de la asignación','Más alto es mejor. Con dos clases es más fácil acertar.',v.cer,{u:'%',techo:100})+uno('Entropía','De 0 a 1; más alto indica clases más separadas.',s.sel.map(r=>r.entropia),{d:2,techo:1})+uno('Clase más pequeña','Una clase muy pequeña es difícil de sostener.',s.sel.map(r=>r.menor),{d:1,u:'%',techo:100});
  $('mEstable').innerHTML=uno('Inicios que llegan a la misma solución','Más alto es mejor; bajo indica varias soluciones posibles.',s.sel.map(r=>100*r.rep),{u:'%',techo:100})+uno('Menor acuerdo al cambiar los datos','El peor resultado de las cinco pruebas de robustez.',v.ac,{u:'%',techo:100})+uno('Diferencia entre las dos clases más parecidas','En su trayectoria laboral, en puntos. Bajo indica que casi repiten la misma trayectoria.',v.min);
  $('tMedidas').innerHTML=tablaDe(['Clases','Parámetros','Log-verosimilitud','BIC','Mejora (menor a mayor grupo)','Mayor asociación sin explicar','Certeza media','Entropía','Clase menor','Inicios que llegan','Menor acuerdo','Clases más parecidas, en puntos'],
    s.sel.map((r,i)=>[r.k,f(r.q),f(r.ll),f(r.bic),m[i]?`${f(v.mejora[i],1)} (${f(Math.min(...m[i]),1)} a ${f(Math.max(...m[i]),1)})`:'–',f(v.res[i],2),v.cer[i]==null?'–':f(v.cer[i])+'%',f(r.entropia,2),f(r.menor,1)+'%',f(100*r.rep)+'%',v.ac[i]==null?'–':f(v.ac[i])+'%',f(v.min[i])]),xs.indexOf(k));
}
function solucion(){
  const s=S(), a=alt(), cl=clases(), todas=[...s.ind];
  $('hClases').textContent=`Solución de ${k} clases: ${CORTO[c]}`;
  $('fichas').innerHTML=cl.map((t,g)=>{const l=s.ind.flatMap(v=>D.cats[v].map((q,j)=>[v,q,100*a.perfil[v][j][g][0],100*s.total[v][j]])).filter(q=>q[1]!='no').sort((x,y)=>Math.abs(y[2]-y[3])-Math.abs(x[2]-x[3])).slice(0,3);
    return `<div><h4>${esc(t)}</h4><span class="nota">${f(100*a.tam[g][0],1)}% ± ${f(100*a.tam[g][1],1)}</span><ul>${l.map(([v,q,x,y])=>`<li>${esc(may(q=='si'?nom(v):nom(v)+': '+nom(q)))}, ${f(x)}% <span class="nota">(${sg(x-y)})</span></li>`).join('')}</ul></div>`}).join('');
  const canales=Object.keys(a.canales), p={...a.perfil,...Object.fromEntries(canales.map(v=>[v,[a.canales[v]]]))}, t={...s.total,...Object.fromEntries(canales.map(v=>[v,D.conjuntos[1].total[v]]))};
  perfil('tPerfil',p,t,D.cats,cl.map((n,i)=>`${n} (${f(100*a.tam[i][0])}%)`),[...s.ind,...canales]);
  if(canales.length)$('tPerfil').insertAdjacentHTML('beforeend','<p class="nota" style="margin-top:8px">Los canales de búsqueda no se usaron para definir estas clases, por lo que no llevan margen de error.</p>');
  const mat=(t,ind)=>`<div class="rueda" tabindex="0" role="region" aria-label="${t}"><h3>${t}</h3><table class="calor"><thead><tr><th></th>${cl.slice(0,-1).map((_,i)=>`<th scope="col">Clase ${i+1}</th>`).join('')}</tr></thead><tbody>${cl.slice(1).map((_,j)=>`<tr><th scope="row">Clase ${j+2}</th>${cl.slice(0,-1).map((_,i)=>{if(i>j)return '<td></td>';const x=dist(a,ind,i,j+1);return `<td class="c${paso(x,CP)}" data-g="Clases ${i+1} y ${j+2}: ${f(x,1)} puntos">${f(x)}</td>`}).join('')}</tr>`).join('')}</tbody></table>${clave('c',tramos(CP,x=>x+''))}</div>`, CP=[5,10,20,30,45], mt=minima(a,TRAY);
  $('nParecido').textContent=`Diferencia media entre los perfiles de cada par, en puntos: 0 si son iguales y 100 si no comparten ninguna respuesta. En trayectoria, las más parecidas son las clases ${mt[1]+1} y ${mt[2]+1}, con ${f(mt[0])} puntos.`;
  $('parecido').innerHTML=mat('Trayectoria laboral',TRAY)+(c?mat('Canales de búsqueda',s.ind.filter(v=>!TRAY.includes(v))):'');
  const R=s.sel[k-1].res, V=(i,j)=>R.find(r=>r[0]==i&&r[1]==j||r[0]==j&&r[1]==i)[2];
  $('tResiduos').innerHTML='<table class="calor"><thead><tr><th></th>'+todas.slice(0,-1).map(i=>`<th scope="col">${esc(nom(i))}</th>`).join('')+'</tr></thead><tbody>'+todas.slice(1).map((i,r)=>`<tr><th scope="row">${esc(nom(i))}</th>`+todas.slice(0,-1).map((j,q)=>q>r?'<td></td>':`<td class="c${paso(V(i,j),CV)}" data-g="${esc(nom(i))} con ${esc(nom(j))}: ${f(V(i,j),3)}">${f(V(i,j),2)}</td>`).join('')+'</tr>').join('')+'</tbody></table>'+clave('c',tramos(CV,x=>f(x,2)));
  const b=x=>x==null?'nadie asignado':`<span class="barrita" style="width:${Math.max(1,x*90)}px" aria-hidden="true"></span> ${f(100*x)}%`;
  $('tCerteza').innerHTML=tablaDe(['Clase','Probabilidad media','Con 80% o más'],[...cl.map((t,g)=>[t,b(a.certeza[0][g]),b(a.certeza[1][g])]),['Total',b(a.certezaTotal[0]),b(a.certezaTotal[1])]]).replaceAll('<td>','<td class="izq">');
  $('tRobustez').innerHTML=tablaDe(['Cambio','Acuerdo',...cl.map((_,i)=>`Clase ${i+1}`),'Inicios que llegan'],Object.entries(a.var).map(([n,v])=>[n,f(v.acuerdo)+'%',...v.dif.map(x=>f(x)),f(100*v.rep)+'%']));
}
function cruce(){
  const id=c+'-'+k, ops=D.conjuntos.flatMap((s,i)=>Object.keys(s.alt).map(q=>[i+'-'+q,`${q} clases, ${CORTO[i]}`])).filter(o=>o[0]!=id);
  if(!ops.some(o=>o[0]==otra))otra=`${1-c}-${D.conjuntos[1-c].elegida}`;
  $('otra').innerHTML=ops.map(([v,t])=>`<option value="${v}"${v==otra?' selected':''}>${t}</option>`).join('');
  const d=D.cruces[otra+'|'+id], M=d||(q=>q[0].map((_,j)=>q.map(r=>r[j])))(D.cruces[id+'|'+otra]), cl=clases(), ot=clases(otra,otra.split('-')[1]);
  $('tCruce').innerHTML=`<table class="calor"><thead><tr><th></th>${cl.map(t=>`<th scope="col">${esc(t)}</th>`).join('')}</tr></thead><tbody>${M.map((r,i)=>`<tr><th scope="row">${esc(ot[i])} (${f(100*suma(r))}%)</th>${r.map((x,j)=>{const p=100*x/suma(r);return `<td class="c${paso(p,CT)}" data-g="${f(p)}% de la ${esc(ot[i].toLowerCase())} de la otra solución">${f(p)}</td>`}).join('')}</tr>`).join('')}</tbody></table>`+clave('c',tramos(CT,x=>x+'%'))+'<p class="nota" style="margin-top:8px">Las filas son las clases de la otra solución y suman 100%.</p>';
}
function comunes(a,cols){
  // La primera categoría de cada variable es la de referencia del modelo; aquí edad y educación van en su orden natural
  let n=0; const natural=(v,l)=>['edad_tramo','educacion'].includes(v)?[l[1],l[0],...l.slice(2)]:l, G=Object.entries(D.covs).map(([v,q])=>[nom(v),natural(v,q.map(x=>[nom(x),por([a.marg[n++]])[0]]))]);
  $('gQuien').innerHTML=puntos(G,cols,a.tam.map(x=>100*x[0]));
  $('tQuien').innerHTML=tablaDe(['Característica',...cols],G.flatMap(([v,r])=>r.map(([q,x])=>[`${may(v)}: ${q}`,...x.map(z=>`${f(z[0])} ± ${f(z[1])}`)])));
  const T=D.trims, W=260,H=130,L=34,R=10,B=106, tope=Math.max(...a.trim.flat().map(x=>100*(x[0]+x[1]))), m=marcas(0,Math.min(100,tope),2), x=i=>L+i*(W-L-R)/(T.length-1), y=v=>B-Math.max(0,Math.min(m.at(-1),v))/m.at(-1)*(B-8), tri=t=>`T${(+t.slice(5)+2)/3} ${t.slice(0,4)}`;
  $('gTrim').innerHTML=cols.map((t,g)=>{const v=a.trim.map(r=>r[g].map(z=>100*z));return `<div><h4>${esc(t)}</h4><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t)} por trimestre">${m.map(q=>`<line x1="${L}" x2="${W-R}" y1="${y(q)}" y2="${y(q)}" stroke="var(--${q?'linea':'eje'})"/><text x="${L-5}" y="${y(q)+4}" text-anchor="end">${f(q,q%1?1:0)}${q==m.at(-1)?'%':''}</text>`).join('')}<polygon fill="var(--serie)" opacity=".15" points="${v.map((q,i)=>x(i)+','+y(q[0]+q[1])).join(' ')} ${v.map((q,i)=>x(i)+','+y(q[0]-q[1])).reverse().join(' ')}"/><polyline fill="none" stroke="var(--serie)" stroke-width="2" stroke-linejoin="round" points="${v.map((q,i)=>x(i)+','+y(q[0])).join(' ')}"/><circle cx="${x(T.length-1)}" cy="${y(v.at(-1)[0])}" r="4" fill="var(--serie)" stroke="var(--sup)" stroke-width="2"/>${T.map((q,i)=>q.endsWith('-01')?`<text x="${x(i)}" y="${H-6}" text-anchor="${i?'middle':'start'}">${tri(q)}</text>`:'').join('')}${T.map((q,i)=>`<rect x="${x(i)-(W-L-R)/12}" y="0" width="${(W-L-R)/6}" height="${H}" fill="transparent" data-g="${tri(q)}: ${f(v[i][0],1)}% ± ${f(v[i][1],1)}"/>`).join('')}</svg></div>`}).join('');
  $('tTrim').innerHTML=tablaDe(['Trimestre',...cols],T.map((t,i)=>[tri(t),...a.trim[i].map(z=>`${f(100*z[0],1)} ± ${f(100*z[1],1)}`)]));
}
function pintar(){
  const des=grupo=='desocupados'; for(const [i,v] of [['desocupados',des],['rConjunto',des],['rClases',des],['potencial',!des]])$(i).hidden=!v;
  if(des){
    if(!S().alt[k])k=S().elegida;
    radios('rClases','k','Clases',Object.keys(S().alt).map(q=>[q,q]),k,v=>{k=+v;pintar();document.querySelector('[name=k]:checked').focus()});
    comparar();solucion();cruce();comunes(alt(),clases());
  }else{
    const P=D.potencial, cols=P.razones.map(r=>may(nom(r)));
    $('gRazones').innerHTML=puntos([['',cols.map((t,i)=>[t,por([[P.tam[i]]])[0]])]],['Porcentaje del grupo'],null,{d:1});
    perfil('tPerfilPot',P.perfil,P.total,P.cats,cols,Object.keys(P.cats));comunes(P,cols);
  }
}
radios('rGrupo','g','',[['desocupados','Desocupados'],['potencial','Fuerza de trabajo potencial']],grupo,v=>{grupo=v;pintar()});
radios('rConjunto','c','Indicadores',[[0,'Trayectoria'],[1,'Trayectoria y búsqueda']],c,v=>{c=+v;k=S().elegida;pintar()});
$('otra').onchange=e=>{otra=e.target.value;cruce()};
pintar();
'''

COMUNAS = r'''<header><div>
<h1>Diferencias de empleo entre comunas</h1>
<p>Compara el empleo de cada comuna con lo esperable según la educación, la edad, los hogares, el trabajo y el territorio de sus residentes. Los márgenes de error son de 95%.</p>
</div></header>
<main>
<section><h2>Resultados principales</h2>
<div class="fichas" id="fichas"></div>
<h3>Cómo leer estas cifras</h3>
<ul class="lee"><li>La <b>brecha</b> es lo observado menos lo esperable, en puntos porcentuales. Se divide en una parte que comparte la región y otra local.</li>
<li>Son asociaciones, no efectos. Una brecha indica que hay más o menos que en comunas de condiciones similares, no una buena o mala gestión.</li>
<li>Se <b>destacan</b> las brechas que superan su margen de error y son inusuales para el tamaño de la comuna. Por azar se espera cerca de una de cada veinte, de modo que estar en la lista no prueba un problema propio de la comuna.</li>
<li>La pobreza, la discapacidad y los recursos municipales no se usan para calcular lo esperable, porque pueden ser en parte consecuencia del desempleo.</li></ul></section>
<div><div class="barra"><div><fieldset id="rRes" aria-label="Resultado"></fieldset><fieldset id="rParte" aria-label="Brecha que se muestra"></fieldset></div></div>
<section><h2 id="hMapa"></h2><p id="pMapa"></p>
<div class="clave" id="cMapa"></div>
<div class="territorio"><div class="pais" id="mPais"></div><div class="junto">
<div class="santiago"><h3>Santiago</h3><div id="mSantiago"></div></div>
<h3>Ver una comuna</h3><div class="controles"><label>Comuna <input type="search" id="elige" list="lComunas" autocomplete="off"></label><datalist id="lComunas"></datalist></div>
<p class="nota">También se puede elegir en el mapa, en el gráfico o en las tablas.</p>
<div id="ficha" aria-live="polite"></div></div></div>
<p class="nota">Isla de Pascua y Juan Fernández están acercadas y ampliadas. Los límites son referenciales y no tienen validez legal.</p></section>
<section><h2 id="hNube"></h2><p>Cada punto es una comuna. Sobre la línea hay más de lo esperable y bajo ella, menos.</p>
<div class="clave"><span><i class="p b4"></i>Destacada, más de lo esperable</span><span><i class="p b0"></i>Destacada, menos de lo esperable</span><span><i class="p" style="background:var(--eje)"></i>Las demás</span></div>
<div id="gNube" style="max-width:760px"></div>
<h3>Comunas destacadas</h3><p class="nota" id="nDestacan"></p><div class="rueda" id="tDestacan" tabindex="0" role="region" aria-label="Comunas destacadas"></div></section></div>
<section><h2>Qué explica las diferencias</h2>
<p>Parte de las diferencias entre comunas que el modelo acierta en comunas que no usó para estimarse. El modelo nuevo usa 22 condiciones de los residentes, todas del censo 2024.</p>
<div class="rueda fija" id="gCuanto" tabindex="0" role="region" aria-label="Cuánto se explica"></div><div class="rueda" id="tCuanto" tabindex="0"></div>
<h3>Aporte de cada grupo de condiciones</h3><p class="nota">Los grupos se superponen, por lo que sus aportes no suman el total. Un valor negativo indica que ese grupo solo predice peor que el promedio.</p><div class="rueda" id="tGrupos" tabindex="0"></div>
<p class="nota" style="margin-top:8px">Las ocupaciones elementales dependen casi por definición de la escolaridad y del peso de la agricultura, por lo que parte de lo explicado no es un hallazgo. En la informalidad no se usa la proporción de independientes por el mismo motivo.</p>
<h3>Condiciones de cada grupo</h3><div class="fichas" id="condiciones"></div></section>
<section id="importancia"><h2>Qué variables se asocian más con la desocupación</h2>
<p id="pImp"></p>
<ul class="lee"><li>Cada cifra indica cuántos puntos cambia la desocupación con una desviación estándar más de la variable, medida entre comunas. Siempre se descuentan escolaridad, edad, inmigrantes, pueblos originarios, ruralidad y población.</li>
<li>Comparar distritos de una misma comuna elimina todo lo que la comuna comparte. Si una asociación desaparece ahí, es probable que refleje otra característica de esas comunas.</li>
<li>Son asociaciones entre lugares, no efectos. No indican qué personas tienen mayor riesgo, y las cuatro comparaciones usan el mismo censo.</li></ul>
<div class="controles"><fieldset id="rVuelta" aria-label="Unidad con que se ordena"></fieldset></div>
<div class="rueda fija" id="gImp" tabindex="0" role="region" aria-label="Asociación de cada variable en las cuatro comparaciones"></div>
<h3>Todas las variables</h3><p class="nota" id="nImp"></p><div class="rueda alta" id="tImp" tabindex="0" role="region" aria-label="Todas las variables"></div>
<ul class="lee" id="lEtiquetas" style="margin-top:10px"></ul>
<h3>Posibles consecuencias del desempleo</h3><p class="nota">Pueden ser en parte resultado de la desocupación. Se prueban una a una y nunca se descuentan de las demás. Los rubros del SII se registran en la casa matriz de la empresa, no donde se trabaja.</p><div class="rueda alta" id="tConsecuencias" tabindex="0" role="region" aria-label="Posibles consecuencias"></div>
<h3>Cuánto aciertan juntas</h3><p class="nota">Parte de las diferencias de desocupación que se acierta en comunas o regiones que no se usaron para estimar.</p><div class="rueda" id="tAcierto" tabindex="0"></div>
<p class="nota" style="margin-top:8px">Las ramas y los oficios describen a quienes tienen trabajo. Si un sector despide, su peso baja cuando sube la desocupación.</p></section>
<section><h2>Tipos de comuna</h2>
<p id="pRegla"></p>
<div class="controles"><fieldset id="rTipos" aria-label="Número de tipos"></fieldset><fieldset id="rForma" aria-label="Forma de la covarianza"></fieldset></div>
<h3 id="hTipos"></h3><p id="nTipos" class="nota"></p>
<div class="mapas" id="mapas"></div>
<div class="clave"><span><i style="background:var(--serie)"></i>Probabilidad de 0,80 o más</span><span><i style="background:var(--suave)"></i>Menos de 0,80, entre dos tipos</span><span><i style="background:var(--eje)"></i>Otro tipo o sin tipo</span></div>
<h3>Perfil de cada tipo</h3><p class="nota">Promedio simple entre comunas y, en la población, media geométrica. El color compara con el promedio de todas, en desviaciones estándar. Las últimas cuatro filas no se usaron para formar los tipos.</p><div class="rueda" id="tPerfil" tabindex="0" role="region" aria-label="Perfil de los tipos"></div>
<h3>Cuánto se separan</h3><div class="controles"><label>Eje horizontal <select id="ejeX"></select></label><label>Eje vertical <select id="ejeY"></select></label><label>Destacar <select id="destaca"></select></label></div><div id="nube" style="max-width:760px"></div>
<h3>Empleo de cada tipo</h3><p class="nota">No se usó para definir los tipos. Los márgenes tratan a cada comuna como una unidad.</p><div class="medidas fija" id="gTasas"></div>
<div class="rueda" id="tTasas" tabindex="0"></div><p class="nota" style="margin-top:8px" id="nTasas"></p>
<h3>Ramas de actividad de los residentes</h3><p class="nota">Porcentaje de los ocupados con rama conocida, censo 2024. El color compara con el total, en puntos.</p><div class="rueda" id="tRamas" tabindex="0" role="region" aria-label="Ramas por tipo"></div>
<h3>Comparar las 28 soluciones</h3><p class="nota">La línea azul es la covarianza elegida arriba y las grises, las otras tres.</p><div class="medidas" id="mAjuste"></div><div class="medidas" id="mSepara"></div>
<h3>Cuánto se pierde al agrupar</h3><p class="nota">La línea punteada es lo que explican las cinco dimensiones sin formar tipos. A diferencia de las cifras de la sección anterior, aquí se mide en las mismas comunas usadas para estimar.</p><div class="medidas" id="mExplica"></div>
<div class="rueda alta" id="tSoluciones" tabindex="0" role="region" aria-label="Soluciones"></div>
<p class="nota" style="margin-top:8px">La covarianza define la forma que puede tener cada grupo. Esférica: los grupos son redondos. Diagonal: cada variable se dispersa distinto en cada grupo. Común: las variables se correlacionan igual en todos. Libre: cada grupo tiene sus propias correlaciones.</p>
<h3>Las cinco dimensiones</h3><p class="nota" id="nEjes"></p><div class="rueda" id="tEjes" tabindex="0"></div></section>
<section><h2>Qué tan sólidos son los resultados</h2>
<p>Las pruebas repiten el modelo con un cambio cada vez. La correlación compara el orden de las comunas según su brecha con el del modelo elegido, y 1 significa el mismo orden.</p>
<div class="rueda" id="tPruebas" tabindex="0" role="region" aria-label="Pruebas"></div>
<h3>¿Queda algo común entre vecinas?</h3><p class="nota">Índice de Moran de lo que el modelo no explica: 0 es azar. Un valor p bajo 0,05 indica que las comunas vecinas aún se parecen.</p><div class="rueda" id="tMoran" tabindex="0"></div>
<h3>Relación con lo que no se usó</h3><p class="nota">Correlación de la brecha total con cada variable, de -1 a 1.</p><div class="rueda" id="tRelacion" tabindex="0"></div>
<h3>Otros límites</h3><ul class="lee"><li id="lConf"></li>
<li>En datos simulados con brechas conocidas, los márgenes contienen el valor real entre 93% y 97% de las veces. La parte regional se subestima cerca de una quinta parte.</li>
<li>El INE oculta la cifra de inmigrantes y de pueblos originarios en cerca de una de cada cuatro manzanas, por lo que ambos están subestimados.</li>
<li>La división entre parte regional y local depende del modelo: una condición que comparte toda la región puede atribuirse a cualquiera de las dos.</li></ul>
<h3>Comunas sin estimación</h3><div id="sinDato"></div></section>
<section><h2>Todas las comunas</h2>
<div class="controles"><label>Buscar <input type="search" id="busca"></label><label>Tipo <select id="filtro"></select></label></div><p class="nota" id="nLista" aria-live="polite"></p>
<div class="rueda alta" id="tLista" tabindex="0" role="region" aria-label="Comunas"></div>
<p class="nota" style="margin-top:8px">Las cifras están en porcentaje y las brechas, en puntos. Las brechas destacadas van en negrita.</p></section>
</main>'''

GUION_COMUNAS = r'''
const R=D.resultados, C=D.comunas, M=D.mapa, F=Object.keys(D.formas), PARTES=['Brecha total','Parte regional','Parte local'], CORTE=[[1,2.5],[1.5,4],[1,2.5]], CS=[-1,-.4,.4,1], CR=[-5,-1.5,1.5,5], N3=R.map(r=>r.n), i0=Object.fromEntries(C.map((c,i)=>[c.c,i])), modeladas=C.map((_,i)=>i).filter(i=>C[i].t), pc=x=>f(x)+'%';
let r=0, parte=0, vuelta=0, sel=C.findIndex(c=>c.n=='Curanilahue'), [k,fo]=D.elegida, orden=0, sube=true;
const region=c=>c.r.replace(/^Región (del |de )?/,''), dato=(i,q=r)=>Array.isArray(C[i].o[q])?C[i].o[q]:null, boton=i=>`<button class="ir" data-ir="${i}">${esc(C[i].n)}</button>`, tipoCorto=i=>!C[i].t?'Sin tipo':D.nombres_tipos[C[i].t[0]]+(C[i].p[0]<.8?', entre dos tipos':''), pm=(o,j)=>`${sg(o[4+j],1)} ± ${f(o[7+j],1)}`;
const tono=(v,c)=>v<=-c[1]?0:v<=-c[0]?1:v<c[0]?2:v<c[1]?3:4;
function elegir(i,ir){sel=i;$('elige').value=C[i].n;ficha();territorio();dispersion();if(ir)$('ficha').scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth'})}
document.addEventListener('click',e=>{const b=e.target.closest?.('[data-ir]');if(b)elegir(+b.dataset.ir,b.tagName=='BUTTON')});
function principales(){
  $('fichas').innerHTML=R.map((x,q)=>{const v=x.destacan, mas=v.filter(i=>dato(i,q)[4]>0), menos=v.filter(i=>dato(i,q)[4]<0).reverse(), l=a=>a.slice(0,3).map(i=>`${boton(i)} (${sg(dato(i,q)[4],1)})`).join(', ')||'ninguna';
    return `<div><h4>${esc(x.n)}</h4><div class="nota">${esc(x.fuente)}, ${x.comunas} comunas</div><ul><li>El modelo explica <b>${pc(x.cuanto.modelo_region)}</b> de las diferencias entre comunas. Con las cinco variables anteriores y la región se explicaba ${pc(x.cuanto.anteriores_region)}.</li><li>Se destacan <b>${v.length}</b> comunas.</li><li>Más de lo esperable: ${l(mas)}.</li><li>Menos de lo esperable: ${l(menos)}.</li></ul></div>`}).join('');
}
function territorio(){
  const c=CORTE[r], nota=(i)=>{const o=i==null?null:dato(i);return i==null?'Sin datos':esc(C[i].n)+': '+(o?`${PARTES[parte].toLowerCase()} ${pm(o,parte)} puntos. Observado ${f(o[0],1)}%, esperable ${f(o[2],1)}%`:'sin estimación, '+C[i].o[r])};
  const dibuja=(j)=>{const p=Object.entries(M.comunas).filter(([,d])=>d[j]).map(([q,d])=>[i0[q],d[j]]).sort((a,b)=>(a[0]==sel)-(b[0]==sel)||marca(a[0])-marca(b[0]));return p.map(([i,d])=>{const o=i==null?null:dato(i);return `<path d="${d}" fill-rule="evenodd" class="${o?'b'+tono(o[4+parte],c):'nada'}${marca(i)?' marca':''}${i==sel?' sel':''}"${i==null?'':` data-ir="${i}"`} data-g="${nota(i)}"/>`}).join('')}, marca=i=>{const o=i==null?null:dato(i);return +!!(o&&(parte==0?o[10]:parte==2?o[11]:0))};
  $('hMapa').textContent=`${R[r].n}: dónde hay más o menos de lo esperable`;
  $('pMapa').textContent=['La brecha total compara con comunas de condiciones similares de todo el país.','La parte regional es lo que comparten las comunas de una misma región, más allá de sus condiciones.','La parte local compara con comunas de condiciones similares de la misma región.'][parte]+` Fuente del dato observado: ${R[r].fuente}.`;
  $('cMapa').innerHTML=[`${f(c[1],1)} puntos o más bajo lo esperable`,'algo menos',`cerca de lo esperable (menos de ${f(c[0],1)})`,'algo más',`${f(c[1],1)} puntos o más sobre lo esperable`].map((t,j)=>`<span><i class="b${j}"></i>${t}</span>`).join('')+'<span><i class="nada"></i>Sin estimación</span>'+(parte==1?'':'<span><i class="borde"></i>Destacada</span>');
  $('mPais').innerHTML=`<svg viewBox="0 0 ${M.ancho} ${M.alto}" role="img" aria-label="Mapa de Chile, ${esc(R[r].n)}, ${PARTES[parte]}">${dibuja(0)}</svg>`; $('mSantiago').innerHTML=`<svg class="rm" viewBox="0 0 ${M.rmAncho} ${M.rmAlto}" role="img" aria-label="Mapa de Santiago">${dibuja(1)}</svg>`;
}
function ficha(){
  const c=C[sel], tp=!c.t?'Sin tipo, porque tiene menos de '+f(D.minimo)+' habitantes o le faltan datos.':c.p[0]<.8?`Entre dos tipos: ${D.nombres_tipos[c.t[0]]} (probabilidad ${f(c.p[0],2)}) y ${D.nombres_tipos[c.t[1]]} (${f(c.p[1],2)}).`:`Tipo: ${D.nombres_tipos[c.t[0]]}, con probabilidad ${f(c.p[0],2)}.`;
  const filas=R.map((x,q)=>{const o=dato(sel,q);return o?[x.n,f(o[0],1)+'%',f(o[2],1)+'%',(o[10]?'<b>':'')+pm(o,0)+(o[10]?'</b>':''),pm(o,1),pm(o,2),o[10]?'Sí':'No']:[x.n,`<span class="nota">${esc(c.o[q])}</span>`,'–','–','–','–','–']});
  const o=dato(sel), frase=o?`En ${esc(c.n)} la cifra de ${R[r].n.toLowerCase()} es ${f(o[0],1)}%. En comunas de condiciones similares del país se espera ${f(o[2],1)}%, y en las de su región, ${f(o[3],1)}%.${r==2?` Por el tamaño de la muestra, la brecha usa una cifra corregida de ${f(o[1],1)}%.`:''}`:`No hay estimación de ${R[r].n.toLowerCase()} para ${esc(c.n)}: ${esc(c.o[r])}.`;
  $('ficha').innerHTML=`<h4>${esc(c.n)}</h4><p class="nota">${esc(region(c))}. ${c.x[D.poblacion]==null?'':f(c.x[D.poblacion])+' habitantes. '}${esc(tp)}</p><p>${frase}</p><div class="rueda">${tablaDe(['','Observado','Esperable','Brecha total','Parte regional','Parte local','Destacada'],filas,r)}</div>`+
   (c.s?`<h4 style="margin-top:16px">Las ocho comunas más parecidas</h4><p class="nota">Según las 22 condiciones, resumidas en cinco dimensiones. No considera la distancia ni el empleo.</p><div class="rueda">${tablaDe(['Comuna','Región',...N3.map(n=>n+', %'),'Brecha en '+N3[r].toLowerCase()],[]).replace('<th scope="col">Región','<th scope="col" class="izq">Región').replace('<tbody></tbody>','<tbody>'+[sel,...c.s].map(i=>`<tr${i==sel?' class="elegida"':''}><th scope="row">${boton(i)}</th><td class="izq">${esc(region(C[i]))}</td>${R.map((_,q)=>`<td>${dato(i,q)?f(dato(i,q)[0],1):'–'}</td>`).join('')}<td>${dato(i)?sg(dato(i)[4],1):'–'}</td></tr>`).join('')+'</tbody>')}</div>`:'');
}
function dispersion(){
  const W=760,H=470,L=56,Rr=14,B=420,A=12, I=C.map((_,i)=>i).filter(i=>dato(i)), v=I.flatMap(i=>[dato(i)[0],dato(i)[2]]), m=marcas(0,Math.max(...v),5), X=x=>L+x/m.at(-1)*(W-L-Rr), Y=y=>B-y/m.at(-1)*(B-A), pos=I.map(i=>[i,X(dato(i)[2]),Y(dato(i)[0])]).sort((a,b)=>dato(a[0])[10]-dato(b[0])[10]);
  $('hNube').textContent=`${R[r].n}: observado y esperable`;
  const D3=R[r].destacan, puestos=[], rot=new Set([...new Set([sel,...D3.slice(0,3),...D3.slice(-3),...D3])].filter(i=>{const p=pos.find(q=>q[0]==i);if(!p)return false;const w=C[i].n.length*7+10, c=[p[1]>W-130?p[1]-8-w:p[1]+8,p[2]-7,w,14];if(puestos.some(o=>c[0]<o[0]+o[2]&&o[0]<c[0]+c[2]&&c[1]<o[1]+o[3]&&o[1]<c[1]+c[3]))return false;puestos.push(c);return true}));
  $('gNube').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Observado y esperable por comuna. Los mismos datos están en la tabla final">${m.map(x=>`<line x1="${X(x)}" x2="${X(x)}" y1="${A}" y2="${B}" stroke="var(--linea)"/><line x1="${L}" x2="${W-Rr}" y1="${Y(x)}" y2="${Y(x)}" stroke="var(--linea)"/><text x="${X(x)}" y="${B+17}" text-anchor="middle">${f(x)}%</text><text x="${L-6}" y="${Y(x)+4}" text-anchor="end">${f(x)}%</text>`).join('')}<line x1="${X(0)}" y1="${Y(0)}" x2="${X(m.at(-1))}" y2="${Y(m.at(-1))}" stroke="var(--tinta2)" stroke-dasharray="6 4" stroke-width="1.5"/><text x="${(W+L)/2}" y="${H-10}" text-anchor="middle" style="font-size:13px">Esperable en comunas de condiciones similares</text>${pos.map(([i,x,y])=>{const o=dato(i);return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${o[10]?5:4}" class="${o[10]?(o[4]>0?'b4':'b0'):'otra'}${i==sel?' sel':''}"/>`}).join('')}${pos.filter(p=>rot.has(p[0])).map(([i,x,y])=>`<text x="${x+(x>W-130?-8:8)}" y="${y+4}" text-anchor="${x>W-130?'end':'start'}" class="v"${i==sel?'':' style="font-weight:500;font-size:12px"'}>${esc(C[i].n)}</text>`).join('')}</svg><p class="nota">Vertical: observado, ${esc(R[r].fuente)}.</p>`;
  const g=$('gNube').firstChild, cerca=e=>{const q=g.getBoundingClientRect(), a=(e.clientX-q.left)/q.width*W, b=(e.clientY-q.top)/q.height*H;let z=null,d=600;pos.forEach(([i,x,y])=>{const u=(x-a)**2+(y-b)**2;if(u<=d){d=u;z=i}});return z};
  g.onpointermove=e=>{const i=cerca(e);if(i==null){$('globo').hidden=true;return}const o=dato(i);globo(e,`${C[i].n}. Observado ${f(o[0],1)}%, esperable ${f(o[2],1)}%, brecha ${pm(o,0)}`)};g.onpointerleave=()=>{$('globo').hidden=true};g.onclick=e=>{const i=cerca(e);if(i!=null)elegir(i)};
  const n=D3.length; $('nDestacan').textContent=`${n} de ${R[r].comunas} comunas. ${r==2?'La brecha usa una cifra corregida por el tamaño de la muestra, por lo que es menor que la resta entre lo observado y lo esperable. ':''}La lista usa la brecha total.`;
  $('tDestacan').innerHTML='<table><thead><tr>'+['Comuna','Región','Observado, %','Esperable, %','Brecha total','Parte regional','Parte local','Tipo'].map((t,j)=>`<th scope="col"${j<2||j==7?' class="izq"':''}>${t}</th>`).join('')+'</tr></thead><tbody>'+D3.map(i=>{const o=dato(i);return `<tr><th scope="row">${boton(i)}</th><td class="izq">${esc(region(C[i]))}</td><td>${f(o[0],1)}</td><td>${f(o[2],1)}</td><td><b>${pm(o,0)}</b></td><td>${sg(o[5],1)}</td><td>${sg(o[6],1)}</td><td class="izq">${esc(tipoCorto(i))}</td></tr>`}).join('')+'</tbody></table>';
}
function explicacion(){
  const E=[['anteriores','Cinco variables de la versión anterior'],['anteriores_region','Cinco variables anteriores y región'],['region','Solo región'],['modelo','Modelo nuevo'],['modelo_region','Modelo nuevo y región']];
  $('gCuanto').innerHTML=puntos([['',E.map(([q,t])=>[t,R.map(x=>[x.cuanto[q],null])])]],N3,null,{ancho:270}); $('tCuanto').innerHTML=tablaDe(['',...N3],[...E.map(([q,t])=>[t,...R.map(x=>pc(x.cuanto[q]))]),['Comunas',...R.map(x=>x.comunas)]],4);
  $('tGrupos').innerHTML='<table><thead><tr><th></th>'+N3.map(n=>`<th scope="colgroup" colspan="2">${esc(n)}</th>`).join('')+'</tr><tr><th></th>'+N3.map(()=>'<th scope="col">Solo este grupo</th><th scope="col">Se pierde al quitarlo</th>').join('')+'</tr></thead><tbody>'+D.grupos.map((g,j)=>`<tr><th scope="row">${esc(g)}</th>${R.map(x=>`<td>${pc(x.solo[j])}</td><td>${f(x.pierde[j],1)} puntos</td>`).join('')}</tr>`).join('')+'</tbody></table>';
  $('condiciones').innerHTML=D.grupos.map(g=>`<div><h4>${esc(g)}</h4><ul>${D.variables.filter(v=>v[1]==g).map(v=>`<li>${esc(v[0].replace(', %','').replace(', años',''))}</li>`).join('')}</ul></div>`).join('');
}
function importancia(){
  const I=D.importancia, i=+vuelta, p=i?2:0, E=Object.keys(I.etiquetas), n=v=>v.n.replace(/, %$/,''), c=(x,b)=>x?`${b&&x[2]?'<b>':''}${sg(x[0],2)} ± ${f(x[1],2)}${b&&x[2]?'</b>':''}`:'–';
  const lista=q=>I.variables.filter(v=>(q?v.capa==3:v.capa<3)&&(!i||v.distrital)).sort((a,b)=>E.indexOf(a.etiqueta)-E.indexOf(b.etiqueta)||Math.abs(b.comp[p][0])-Math.abs(a.comp[p][0])), T=lista(0);
  $('pImp').textContent=`Evalúa por separado ${I.variables.length} variables con el censo 2024, en ${f(I.unidades[0])} comunas y en ${f(I.unidades[1])} distritos censales con ${I.minimo} o más personas en la fuerza de trabajo. ${T.filter(v=>v.etiqueta=='consistente').length} de las ${T.length} que se pueden ordenar por ${i?'distrito':'comuna'} son consistentes, sin contar las posibles consecuencias del desempleo.`;
  $('gImp').innerHTML=puntos(E.slice(0,-1).map(e=>[I.etiquetas[e][0],T.filter(v=>v.etiqueta==e).map(v=>[n(v),v.comp])]).filter(g=>g[1].length),I.comparaciones,null,{u:'',d:2,ancho:300,signo:1});
  const cab=['','Resultado',...I.comparaciones,'Ajuste completo','Pruebas que se mantienen'], fila=v=>[v.n+(v.distrital?'':' †'),I.etiquetas[v.etiqueta][0],...v.comp.map(x=>c(x,1)),c(v.doble[i],1),v.firme[i]?`${v.firme[i][0]} de ${v.firme[i][1]}`:'–'];
  $('nImp').textContent=`Puntos de desocupación con su margen de error. En negrita, las diferencias claras después de corregir por el número de variables probadas. El ajuste completo descuenta además las otras variables que elige lasso.${i?'':' El signo † indica que no hay datos por distrito.'}`;
  $('tImp').innerHTML=tablaDe(cab,T.map(fila)); $('tConsecuencias').innerHTML=tablaDe(cab,lista(1).map(fila));
  $('lEtiquetas').innerHTML=Object.values(I.etiquetas).map(([a,b])=>`<li><b>${esc(a)}:</b> ${esc(b)}.</li>`).join('');
  $('tAcierto').innerHTML=tablaDe(['','Comunas, otras comunas','Comunas, otras regiones','Distritos, otras comunas','Distritos, otras regiones'],I.acierto.map(([t,...v])=>[t,...v.map(pc)]));
}
function solidez(){
  $('tPruebas').innerHTML=tablaDe(['','Comunas','Correlación, brecha total','Correlación, parte local','Destacadas que se mantienen','Destacadas nuevas'],R.flatMap(x=>x.pruebas.map(p=>[x.n+'. '+p[0],p[1],f(p[2],2),f(p[3],2),`${p[4]} de ${p[5]}`,p[6]])));
  $('tMoran').innerHTML=tablaDe(['',...N3],['Sin región','Con región'].map((t,j)=>[t,...R.map(x=>`${f(x.moran[j][0],2)} (p = ${f(x.moran[j][1],3)})`)]));
  $('tRelacion').innerHTML=tablaDe(['',...N3],D.descriptores.map((t,j)=>[t,...R.map(x=>f(x.relacion[j],2))]));
  $('lConf').textContent=`La informalidad proviene de una encuesta con pocos casos por comuna. En promedio, solo ${pc(100*R[2].conf)} de la diferencia medida entre una comuna y lo esperable en su región se considera real y el resto, error de muestreo. Por eso sus brechas son cautas y sus márgenes, amplios.`;
  $('sinDato').innerHTML=R.map((x,q)=>{const g={};C.forEach(c=>{if(!Array.isArray(c.o[q]))(g[c.o[q]]??=[]).push(c.n)});return `<h4>${esc(x.n)}</h4><ul class="lee">${Object.entries(g).map(([t,v])=>`<li>${esc(may(t))} (${v.length}): ${esc(v.join(', '))}.</li>`).join('')}</ul>`}).join('');
}
const V=[...D.variables.map(v=>v[0]),...D.descriptores,...N3.map(n=>n+', %')], nv=D.variables.length, val=(i,j)=>j<nv?C[i].x[j]:j<nv+4?C[i].d[j-nv]:dato(i,j-nv-4)?.[0]??null, dv=j=>j==D.poblacion?0:1;
const s=()=>D.soluciones.find(x=>x.k==k&&x.forma==fo), buena=x=>x.k==D.elegida[0]&&x.forma==D.elegida[1], nombres=x=>[...Array(x.k).keys()].map(i=>buena(x)?D.nombres_tipos[i]:`Tipo ${i+1}`), cuenta=(x,t)=>x.tipo.filter(q=>q===t).length;
const difiere=(filas,cols,c)=>`<table class="calor"><thead><tr><th></th>${cols.map(t=>`<th scope="col">${esc(t)}</th>`).join('')}<th scope="col">Total</th></tr></thead><tbody>`+filas.map(([n,v,t,de,fm=q=>f(q,1)])=>`<tr><th scope="row">${esc(n)}</th>${v.map(x=>x==null?'<td>–</td>':`<td class="d${paso((x-t)/de,c)}">${fm(x)}</td>`).join('')}<td class="tot">${fm(t)}</td></tr>`).join('')+'</tbody></table>';
function comparar(){
  const xs=[1,2,3,4,5,6,7], min=Math.min(...D.soluciones.map(q=>q.bic)), g=(titulo,nota,y,o={})=>porNumero({titulo,nota,xs,sel:k,uno:['tipo','tipos'],series:[...F.filter(q=>q!=fo),fo].map(q=>({x:xs,y:xs.map(n=>y(D.soluciones.find(z=>z.k==n&&z.forma==q))),gris:q!=fo,nombre:D.formas[q]})),...o}), dos=x=>x.k>1;
  $('mAjuste').innerHTML=g('BIC, diferencia con el mejor','Más bajo es mejor. Diferencias pequeñas no alcanzan para elegir.',q=>q.bic-min)+g('Estabilidad al remuestrear','1 si se forman los mismos grupos, cerca de 0 si es azar.',q=>dos(q)?q.estable:null,{d:2,techo:1})+g('Estabilidad sin comunas extremas','Igual que la anterior, al quitar las comunas más atípicas.',q=>dos(q)?q.sin_extremas:null,{d:2,techo:1});
  $('mSepara').innerHTML=g('Comunas entre dos tipos','Con probabilidad menor que 0,80 de pertenecer al suyo.',q=>dos(q)?q.dudosas:null)+g('Comunas en el tipo más pequeño','Un tipo con muy pocas comunas describe casos, no un grupo.',q=>q.menor);
  $('mExplica').innerHTML=R.map((x,i)=>g(x.n,'Parte de las diferencias entre comunas que recogen los tipos.',q=>100*q.explica[i],{u:'%',refs:[['Cinco dimensiones',100*D.recta[i]]]})).join('');
  $('tSoluciones').innerHTML=tablaDe(['Tipos','Covarianza','BIC','Estabilidad','Estabilidad sin extremas','Comunas entre dos tipos','Tipo más pequeño',...N3.map(n=>'Explica '+n.toLowerCase())],D.soluciones.map(q=>[q.k,D.formas[q.forma],f(q.bic),dos(q)?f(q.estable,2):'–',dos(q)?f(q.sin_extremas,2):'–',dos(q)?q.dudosas:'–',q.menor,...q.explica.map(e=>pc(100*e))]),D.soluciones.indexOf(s()));
}
function solucion(){
  const x=s(), N=nombres(x), T=N.map((_,i)=>i), n=modeladas.length;
  $('hTipos').textContent=`Solución de ${k} ${k==1?'tipo':'tipos'}, covarianza ${D.formas[fo]}`;
  $('nTipos').textContent=`Los tipos van de los más urbanos a los más rurales. ${k>1?x.dudosas+' de '+n+' comunas quedan entre dos tipos.':''} Solo la solución elegida tiene nombres.`;
  const uso=(j,t)=>Object.entries(M.comunas).filter(([,d])=>d[j]).map(([q,d])=>{const i=i0[q], a=i==null?null:x.tipo[i], si=a===t;return `<path d="${d[j]}" fill-rule="evenodd"${si?` class="${x.prob[i]>=.8?'si':'no'}"`:''} data-g="${a==null?(i==null?'Sin datos':esc(C[i].n)+': sin tipo'):esc(C[i].n)+': '+esc(N[a])+', probabilidad '+f(x.prob[i],2)}"/>`}).join('');
  $('mapas').innerHTML=T.map(t=>`<div><strong>${esc(N[t])}</strong><div class="nota">${cuenta(x,t)} comunas. Las más pobladas: ${esc(modeladas.filter(i=>x.tipo[i]===t).sort((a,b)=>C[b].x[D.poblacion]-C[a].x[D.poblacion]).slice(0,4).map(i=>C[i].n).join(', ')||'ninguna')}</div><svg viewBox="0 0 ${M.ancho} ${M.alto}" role="img" aria-label="Mapa de ${esc(N[t])}">${uso(0,t)}</svg><svg class="rm" viewBox="0 0 ${M.rmAncho} ${M.rmAlto}" role="img" aria-label="Santiago, ${esc(N[t])}">${uso(1,t)}</svg></div>`).join('');
  const est=j=>{const v=modeladas.map(i=>val(i,j)).filter(q=>q!=null).map(q=>j==D.poblacion?Math.log(q):q), a=suma(v)/v.length;return [a,Math.sqrt(suma(v.map(q=>(q-a)**2))/v.length)]};
  $('tPerfil').innerHTML=difiere([...D.variables.map((v,j)=>[v[0],x.media[j],...est(j),j==D.poblacion?q=>f(Math.exp(q)):undefined]),...D.descriptores.map((v,j)=>[v,x.desc[j],...est(nv+j)])],N.map((t,i)=>`${t} (${cuenta(x,i)})`),CS)+clave('d',['1 desviación o más bajo el total','algo menor','parecido al total','algo mayor','1 desviación o más sobre el total']);
  const antes=$('filtro').value; $('destaca').innerHTML=N.map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join(''); $('filtro').innerHTML='<option value="">todos</option>'+D.nombres_tipos.map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join('')+'<option value="d">entre dos tipos</option>'; $('filtro').value=antes;
  $('gTasas').innerHTML=D.tasas.map((t,j)=>`<div><h4>${esc(t)}</h4>${x.tasas[j].some(q=>q)?puntos([['',N.map((q,i)=>[q.length>24?q.slice(0,23)+'…':q,[x.tasas[j][i]]])]],[''],null,{d:1,ancho:170,cab:4}):'<p class="nota">Sin cifras: muy pocas comunas.</p>'}</div>`).join('');
  $('tTasas').innerHTML=tablaDe(['',...N],[...D.tasas.map((t,j)=>[t,...x.tasas[j].map(q=>q?f(q[0],1)+(q[1]==null?'':' ± '+f(q[1],1)):'–')]),['Desocupados entrevistados, ENE',...x.entrevistas[0].map(q=>f(q))],['Fuerza potencial entrevistada, ENE',...x.entrevistas[1].map(q=>f(q))],['Asalariados formales por cada 100 ocupados residentes, SII y censo',...x.formales.map(q=>f(q))],['Renta neta mensual por asalariado, UF, SII',...x.renta.map(q=>f(q,1))]]);
  $('nTasas').textContent=`Las cifras de la ENE no se informan si el tipo tiene menos de ${D.minComunas} comunas. El SII cuenta a los asalariados donde está registrada la empresa, por lo que infla las comunas con casas matrices.`;
  $('tRamas').innerHTML=difiere(D.ramas.map((q,j)=>[q,x.ramas[j],D.ramasTotal[j],1]),N,CR)+claveDif('puntos',CR);
  nube();
}
function nube(){
  const x=s(), a=+$('ejeX').value, b=+$('ejeY').value, t=+$('destaca').value, W=760,H=440,L=56,Rr=14,B=392,A=12, I=modeladas.filter(i=>val(i,a)!=null&&val(i,b)!=null), P=I.map(i=>[val(i,a),val(i,b)]), eje=(j,i)=>{const v=P.map(p=>p[i]);if(j!=D.poblacion){const m=marcas(Math.min(...v),Math.max(...v),5);return [m,q=>(q-m[0])/(m.at(-1)-m[0])]}return [[1000,10000,100000,1000000],q=>(Math.log10(q)-3)/3]};
  const [mx,ex]=eje(a,0), [my,ey]=eje(b,1), X=v=>L+ex(v)*(W-L-Rr), Y=v=>B-ey(v)*(B-A), xy=P.map(p=>[X(p[0]),Y(p[1])]), pt=I.map((_,j)=>j).sort((i,j)=>(x.tipo[I[i]]===t)-(x.tipo[I[j]]===t)), esc10=j=>j==D.poblacion?' (escala logarítmica)':'', N=nombres(x);
  $('nube').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(V[a])} y ${esc(V[b])} de cada comuna">${mx.map(v=>`<line x1="${X(v)}" x2="${X(v)}" y1="${A}" y2="${B}" stroke="var(--linea)"/><text x="${X(v)}" y="${B+17}" text-anchor="middle">${f(v)}</text>`).join('')}${my.map(v=>`<line x1="${L}" x2="${W-Rr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--linea)"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${f(v)}</text>`).join('')}<text x="${(W+L)/2}" y="${H-10}" text-anchor="middle" style="font-size:13px">${esc(V[a])}${esc10(a)}</text>${pt.map(j=>{const i=I[j];return `<circle cx="${xy[j][0].toFixed(1)}" cy="${xy[j][1].toFixed(1)}" r="4" fill="var(--${x.tipo[i]!==t?'eje':x.prob[i]>=.8?'serie':'suave'})" stroke="var(--sup)" stroke-width="1"/>`}).join('')}</svg><p class="nota">Vertical: ${esc(V[b])}${esc10(b)}. En azul, las comunas del tipo destacado, más claro si quedan entre dos tipos.</p>`;
  const g=$('nube').firstChild;
  g.onpointermove=e=>{const q=g.getBoundingClientRect(), px=(e.clientX-q.left)/q.width*W, py=(e.clientY-q.top)/q.height*H;let z=-1,m=900;xy.forEach((p,j)=>{const d=(p[0]-px)**2+(p[1]-py)**2;if(d<m){m=d;z=j}});if(z<0){$('globo').hidden=true;return}globo(e,`${C[I[z]].n}, ${N[x.tipo[I[z]]]}. ${V[a]}: ${f(P[z][0],dv(a))} · ${V[b]}: ${f(P[z][1],dv(b))}`)};g.onpointerleave=()=>{$('globo').hidden=true};
}
function lista(){
  const llano=q=>q.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase(), q=llano($('busca').value.trim()), t=$('filtro').value, cab=['Comuna','Región','Tipo',...N3.flatMap(n=>[n,'Esperable','Brecha'])];
  const L=C.map((c,i)=>({i,v:[c.n,region(c),tipoCorto(i),...R.flatMap((_,j)=>{const o=dato(i,j);return o?[o[0],o[2],o[4]]:[null,null,null]})]})).filter(({i,v})=>(llano(v[0]).includes(q)||llano(v[1]).includes(q))&&(t===''||(t=='d'?C[i].t&&C[i].p[0]<.8:C[i].t?.[0]==+t))).sort((a,b)=>{const x=a.v[orden],y=b.v[orden];return (x==null)-(y==null)||(typeof x=='number'?x-y:String(x).localeCompare(String(y),'es'))*(sube?1:-1)||a.v[0].localeCompare(b.v[0],'es')});
  $('nLista').textContent=`${L.length} de ${C.length} comunas`;
  $('tLista').innerHTML='<table><thead><tr>'+cab.map((h,j)=>`<th scope="col"${j<3?' class="izq"':''} aria-sort="${j!=orden?'none':sube?'ascending':'descending'}"><button data-i="${j}" aria-label="Ordenar por ${esc(j>2?N3[Math.floor((j-3)/3)]+', '+h.toLowerCase():h)}">${esc(h)}${j==orden?(sube?' ▲':' ▼'):''}</button></th>`).join('')+'</tr></thead><tbody>'+L.map(({i,v})=>`<tr><th scope="row">${boton(i)}</th><td class="izq">${esc(v[1])}</td><td class="izq">${esc(v[2])}</td>${v.slice(3).map((z,j)=>{const b=j%3==2&&dato(i,(j-2)/3)?.[10];return `<td>${b?'<b>':''}${z==null?'–':j%3==2?sg(z,1):f(z,1)}${b?'</b>':''}</td>`}).join('')}</tr>`).join('')+'</tbody></table>';
  $('tLista').querySelectorAll('thead button').forEach(b=>b.onclick=()=>{const j=+b.dataset.i;sube=j==orden?!sube:true;orden=j;lista();$('tLista').querySelector(`[data-i="${j}"]`).focus()});
}
const vista=()=>{territorio();ficha();dispersion()}, tipos=()=>{comparar();solucion()};
{const e=D.soluciones.find(buena), l=D.soluciones.reduce((a,b)=>a.bic<b.bic?a:b);
$('pRegla').textContent=`Los tipos son una etiqueta para leer el mapa, no grupos separados: ${e.dudosas} de ${modeladas.length} comunas quedan entre dos. Se eligió la solución de ${e.k} tipos con covarianza ${D.formas[e.forma]}. La de ${l.k} tipos con covarianza ${D.formas[l.forma]} ajusta mejor según el BIC, pero es menos estable al remuestrear (${f(l.estable,2)} frente a ${f(e.estable,2)}) y se lee peor.`;}
$('nEjes').textContent=`Resumen ${pc(100*suma(D.varianza))} de la variación de las 22 condiciones. Con ellas se forman los tipos y se buscan las comunas parecidas. El signo indica si la condición sube o baja con la dimensión.`;
$('tEjes').innerHTML=tablaDe(['','Variación','Condiciones que más pesan'],D.ejes.map((e,j)=>[`Dimensión ${j+1}`,pc(100*D.varianza[j]),`<span class="largo">${e.map(([n,v])=>esc(n.replace(', %','').replace(', años',''))+' ('+sg(v,2)+')').join(', ')}</span>`]));
$('ejeX').innerHTML=$('ejeY').innerHTML=V.map((v,i)=>`<option value="${i}">${esc(v)}</option>`).join(''); $('ejeX').value=0; $('ejeY').value=D.variables.findIndex(v=>v[0].startsWith('Agricultura'));
$('lComunas').innerHTML=C.map(c=>`<option value="${esc(c.n)}">`).join('');
$('elige').onchange=()=>{const t=$('elige').value.trim().toLowerCase(), i=C.findIndex(c=>c.n.toLowerCase()==t);if(i>=0)elegir(i);else $('elige').value=C[sel].n};
for(const i of ['ejeX','ejeY','destaca'])$(i).onchange=nube;
$('busca').oninput=$('filtro').onchange=lista;
radios('rRes','r','Resultado',N3.map((n,i)=>[i,n]),0,v=>{r=+v;vista()});
radios('rParte','parte','Mostrar',PARTES.map((n,i)=>[i,n]),0,v=>{parte=+v;territorio()});
radios('rTipos','k','Tipos',[1,2,3,4,5,6,7].map(q=>[q,q]),k,v=>{k=+v;tipos()});
radios('rForma','fo','Covarianza',F.map(q=>[q,may(D.formas[q])]),fo,v=>{fo=v;tipos()});
if(D.importancia){radios('rVuelta','vuelta','Ordenar por',[[0,'Comunas'],[1,'Distritos']],0,v=>{vuelta=v;importancia()});importancia()}else $('importancia').hidden=true;
principales();explicacion();solidez();tipos();$('elige').value=C[sel].n;vista();lista();
'''

def comunas():
    with open(TIPOLOGIA, encoding='utf-8') as a: t = json.load(a)
    i = None  # sin importancia.json, la página se escribe sin esa sección
    if os.path.exists(IMPORTANCIA):
        with open(IMPORTANCIA, encoding='utf-8') as a: i = json.load(a)
    m = mapa()
    if sobran := {c['c'] for c in t['comunas'] if 't' in c} - set(m['comunas']): raise SystemExit(f'Comunas sin límites en el mapa: {sobran}')
    pagina('comunas.html', 'Diferencias de empleo entre comunas', COMUNAS, GUION_COMUNAS, {**t, 'mapa': m, 'importancia': i})

def main():
    with open(MODELOS, encoding='utf-8') as a: pagina('personas.html', 'Modelos de personas sin trabajo', PERSONAS, GUION_PERSONAS, json.load(a))
    comunas()

if __name__ == '__main__':
    main()
