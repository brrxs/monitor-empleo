# Perfilamiento: escribe perfilamiento/local/personas.html y comunas.html, para comparar las soluciones alternativas de los modelos.
# Lee lo que dejan modelos.py y tipologia.py, y los límites comunales de chilemapas. No estima nada.
import json, math, os
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from construir import LOCAL, bajar
from inspeccion import NOMBRES, PAGINA
from tipologia import JSON as TIPOLOGIA

ETIQUETAS = {**NOMBRES, 'dos_o_mas': 'dos o más', 'menores_6': 'niños menores de 6 años en el hogar', 'ocupados_en_hogar': 'ocupados en el hogar', 'tipo_comuna': 'tipo de comuna', 'parentesco': 'parentesco con el proveedor',
             'separado_divorciado_viudo': 'separado, divorciado o viudo', 'renuncia_otra': 'otra renuncia', 'cierre_o_fin_cuenta_propia': 'cierre o fin de cuenta propia', 'canal_curriculum': 'busca por currículum',
             'canal_empleadores': 'busca con empleadores', 'canal_contactos': 'busca por contactos', 'canal_avisos': 'busca por avisos', 'nacionalidad_chilena': 'nacionalidad chilena'}
MODELOS = os.path.join(LOCAL, 'modelos.json')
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
// Puntos con margen de error. grupos: [[título,[[fila,[[valor,error],...]]]]]; una columna por clase o tipo
function puntos(grupos,cols,refs,{u='%',d=0,ancho=250,cab=36}={}){
  const C=Math.max(104,Math.min(220,(1090-ancho)/cols.length)), F=21, filas=grupos.reduce((s,g)=>s+g[1].length+(g[0]?1:0),0), H=filas*F+cab+34, tope=Math.max(...grupos.flatMap(g=>g[1].flatMap(r=>r[1].map(v=>v?v[0]+(v[1]||0):0)))), m=marcas(0,Math.min(100,tope)).filter(v=>v<=100), x=(c,v)=>ancho+c*C+8+v/m.at(-1)*(C-24); let y=cab+8, s='';
  const W=ancho+C*cols.length;
  cols.forEach((c,k)=>{const q=c.lastIndexOf(' '), p=c.includes(' · ')?c.split(' · '):c.length*6.8>C&&q>0?[c.slice(0,q),c.slice(q+1)]:[c];s+=`<text x="${x(k,0)}" y="12" style="fill:var(--tinta);font-size:12px;font-weight:600">${esc(p[0])}</text><text x="${x(k,0)}" y="27"${c.includes(' · ')?'':' style="fill:var(--tinta);font-size:12px;font-weight:600"'}>${esc(p[1]&&p[1].length*5.6>C?p[1].slice(0,Math.floor(C/5.6)-1)+'…':p[1]||'')}</text>`+m.map(v=>`<line x1="${x(k,v)}" x2="${x(k,v)}" y1="${cab}" y2="${H-24}" stroke="var(--${v?'linea':'eje'})"/><text x="${x(k,v)}" y="${H-8}" text-anchor="middle">${v}${v==m.at(-1)?u:''}</text>`).join('')+(refs?`<line x1="${x(k,refs[k])}" x2="${x(k,refs[k])}" y1="${cab}" y2="${H-24}" stroke="var(--tinta2)" stroke-width="1.5" stroke-dasharray="6 4"/>`:'')});
  for(const [t,fs] of grupos){if(t)s+=`<text x="0" y="${y+14}" style="fill:var(--tinta);font-size:13px;font-weight:600">${esc(may(t))}</text>`,y+=F;for(const [n,v] of fs){s+=`<text x="12" y="${y+14}" style="fill:var(--tinta);font-size:13px">${esc(n)}</text>`+v.map((q,k)=>{if(!q)return `<text x="${x(k,0)+4}" y="${y+14}">sin dato</text>`;const [a,e]=q,l=v=>x(k,Math.max(0,Math.min(m.at(-1),v)));return (e==null?'':`<line x1="${l(a-e)}" x2="${l(a+e)}" y1="${y+10}" y2="${y+10}" stroke="var(--serie)" stroke-width="2"/>`)+`<circle cx="${l(a)}" cy="${y+10}" r="4.5" fill="var(--serie)" stroke="var(--sup)" stroke-width="1.5"/><rect x="${x(k,0)-6}" y="${y}" width="${C-4}" height="${F}" fill="transparent" data-g="${esc(cols[k])}. ${esc(t?may(t)+', '+n:n)}: ${f(a,d)}${u}${e==null?'':' ± '+f(e,d)}"/>`}).join('');y+=F}}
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
<h1>Tipología de comunas</h1>
<p id="pIntro"></p>
</div></header>
<div class="barra"><div><fieldset id="rTipos" aria-label="Número de tipos"></fieldset><fieldset id="rForma" aria-label="Forma de la covarianza"></fieldset></div></div>
<main>
<section><h2>Comparar alternativas</h2>
<p id="pRegla"></p>
<div class="clave"><span><i class="l" style="background:var(--serie)"></i>Covarianza elegida arriba</span><span><i class="l" style="background:var(--eje)"></i>Las otras tres</span></div>
<h3>¿Ajusta y es estable?</h3><div class="medidas" id="mAjuste"></div>
<h3>¿Separa bien a las comunas?</h3><div class="medidas" id="mSepara"></div>
<h3>¿Sirve para describir el empleo?</h3><p id="pExplica"></p><div class="medidas" id="mExplica"></div>
<details><summary>Ver las 28 soluciones como tabla</summary><div class="rueda" id="tSoluciones" tabindex="0"></div></details>
<details><summary>Qué significa la covarianza</summary><p class="nota" style="margin-top:8px">Define la forma que puede tener cada grupo. Esférica: los grupos son redondos. Diagonal: cada variable se dispersa distinto en cada grupo, sin correlaciones dentro de él. Común: las variables se correlacionan igual en todos los grupos. Libre: cada grupo tiene sus propias correlaciones, lo que exige más parámetros.</p></details></section>
<section><h2 id="hTipos"></h2>
<p id="nTipos" class="nota"></p>
<h3>Dónde están</h3><div class="mapas" id="mapas"></div>
<div class="clave"><span><i style="background:var(--serie)"></i>Probabilidad de 0,80 o más</span><span><i style="background:var(--suave)"></i>Menos de 0,80</span><span><i style="background:var(--eje)"></i>Otro tipo o sin tipo</span></div>
<p class="nota" style="margin-top:8px">El recuadro amplía Santiago. Isla de Pascua y Juan Fernández están acercadas y ampliadas. Los límites son referenciales y no tienen validez legal.</p>
<h3>Condiciones que los definen</h3><p class="nota">Promedio simple entre comunas. El color compara con el promedio de todas, en desviaciones estándar.</p><div class="rueda" id="tPerfil" tabindex="0" role="region" aria-label="Perfil de los tipos"></div>
<h3>Cuánto se separan</h3><div class="controles"><label>Eje horizontal <select id="ejeX"></select></label><label>Eje vertical <select id="ejeY"></select></label><label>Destacar <select id="destaca"></select></label></div><div id="nube" style="max-width:760px"></div></section>
<section><h2>Empleo de cada tipo</h2>
<p>No se usó para definir los tipos. Los márgenes de error son de 95% y tratan a cada comuna como una unidad.</p>
<div class="medidas fija" id="gTasas"></div>
<details><summary>Ver como tabla</summary><div class="rueda" id="tTasas" tabindex="0"></div></details>
<p class="nota" style="margin-top:8px" id="nTasas"></p>
<h3>Ramas de actividad de los residentes</h3><p class="nota">Porcentaje de los ocupados con rama conocida, censo 2024. El color compara con el total, en puntos.</p><div class="rueda" id="tRamas" tabindex="0" role="region" aria-label="Ramas por tipo"></div>
<details><summary>Ver todas las ramas</summary><div class="rueda" id="tRamasTodas" tabindex="0"></div></details></section>
<section><h2>Buscar comunas</h2>
<div class="controles"><label>Comuna <input type="search" id="busca"></label><label>Tipo <select id="filtro"></select></label></div><p class="nota" id="nLista" aria-live="polite"></p>
<div class="rueda alta" id="tLista" tabindex="0" role="region" aria-label="Comunas"></div>
<p class="nota" style="margin-top:8px">La desocupación y la participación son del censo 2024. La ENE no permite estimar cifras por comuna.</p></section>
</main>'''

GUION_COMUNAS = r'''
const F=Object.keys(D.formas), CS=[-1,-.4,.4,1], CR=[-5,-1.5,1.5,5]; let k=D.elegida[0], fo=D.elegida[1], orden=0, sube=true;
const V=[...D.variables.map(v=>v.replace(' (media geométrica)','').replace(', %','')),'Desocupación, censo','Participación laboral, censo'], VU=V.map((_,i)=>i==2?'':'%'), val=(m,j)=>j==2?Math.exp(m[4]):m[j+2]*(j==3||j==4?100:1);
const s=()=>D.soluciones.find(x=>x.k==k&&x.forma==fo), nombres=x=>[...Array(x.k).keys()].map(i=>`Tipo ${i+1}`+(x.k==D.elegida[0]&&x.forma==D.elegida[1]?' · '+D.nombres_tipos[i]:'')), cuenta=(x,t)=>x.tipo.filter(q=>q==t).length;
const difiere=(filas,cols,c,dec)=>`<table class="calor"><thead><tr><th></th>${cols.map(t=>`<th scope="col">${esc(t)}</th>`).join('')}<th scope="col">Total</th></tr></thead><tbody>`+filas.map(([n,v,t,de,fm])=>`<tr><th scope="row">${esc(n)}</th>${v.map((x,i)=>x==null?'<td>–</td>':`<td class="d${paso((x-t)/de,c)}">${(fm||(q=>f(q,1)))(x)}</td>`).join('')}<td class="tot">${(fm||(q=>f(q,1)))(t)}</td></tr>`).join('')+'</tbody></table>';
function comparar(){
  const xs=[1,2,3,4,5,6,7], min=Math.min(...D.soluciones.map(q=>q.bic)), g=(titulo,nota,y,o={})=>porNumero({titulo,nota,xs,sel:k,uno:['tipo','tipos'],series:[...F.filter(q=>q!=fo),fo].map(q=>({x:xs,y:xs.map(n=>y(D.soluciones.find(z=>z.k==n&&z.forma==q))),gris:q!=fo,nombre:D.formas[q]})),...o}), dos=x=>x.k>1;
  $('mAjuste').innerHTML=g('BIC, diferencia con el mejor','Más bajo es mejor. Diferencias pequeñas no alcanzan para elegir.',q=>q.bic-min)+g('Estabilidad al remuestrear','1 si se forman los mismos grupos; cerca de 0, grupos al azar.',q=>dos(q)?q.estable:null,{d:2,techo:1})+g('Estabilidad sin comunas extremas','Igual que la anterior, al quitar las comunas más atípicas.',q=>dos(q)?q.sin_extremas:null,{d:2,techo:1});
  $('mSepara').innerHTML=g('Comunas con tipo dudoso','Con probabilidad menor que 0,80 de pertenecer a su tipo.',q=>dos(q)?q.dudosas:null)+g('Comunas en el tipo más pequeño','Un tipo con muy pocas comunas describe casos, no un grupo.',q=>q.menor);
  const C=D.continuas, e=(i,t)=>g(t,'Parte de las diferencias entre comunas que recogen los tipos.',q=>100*q.explica[i],{u:'%',refs:[['Un índice continuo',100*C.indice[i]],['Las cinco variables',100*C.variables[i]]]});
  $('pExplica').textContent=`Las líneas punteadas muestran cuánto se explica sin formar tipos: con las cinco variables por separado o con un solo índice que las resume. El índice recoge ${f(100*C.varianza)}% de la variación conjunta de las cinco. Mientras más abajo quedan los tipos, más información se pierde al agrupar.`;
  $('mExplica').innerHTML=e(0,'Desocupación, censo 2024')+e(1,'Participación laboral, censo 2024');
  $('tSoluciones').innerHTML=tablaDe(['Tipos','Covarianza','BIC','Estabilidad','Estabilidad sin extremas','Comunas dudosas','Tipo más pequeño','Explica desocupación','Explica participación'],D.soluciones.map(q=>[q.k,D.formas[q.forma],f(q.bic),dos(q)?f(q.estable,2):'–',dos(q)?f(q.sin_extremas,2):'–',dos(q)?q.dudosas:'–',q.menor,f(100*q.explica[0])+'%',f(100*q.explica[1])+'%']),D.soluciones.indexOf(s()));
}
function solucion(){
  const x=s(), N=nombres(x), T=N.map((_,i)=>i), i0=Object.fromEntries(D.comunas.map((m,i)=>[m[0],i])), M=D.mapa;
  $('hTipos').textContent=`Solución de ${k} ${k==1?'tipo':'tipos'}, covarianza ${D.formas[fo]}`;
  $('nTipos').textContent=`Los tipos van de menor a mayor pobreza por ingresos. ${k>1?x.dudosas+' de '+D.comunas.length+' comunas tienen un tipo dudoso.':''}`;
  const uso=(j,t)=>Object.entries(M.comunas).filter(([,d])=>d[j]).map(([q,d])=>{const i=i0[q], si=i!=null&&x.tipo[i]==t;return `<path d="${d[j]}" fill-rule="evenodd"${si?` class="${x.prob[i]>=.8?'si':'no'}"`:''} data-g="${i==null?'Sin datos completos':esc(D.comunas[i][1])+': tipo '+(x.tipo[i]+1)+', probabilidad '+f(x.prob[i],2)}"/>`}).join('');
  $('mapas').innerHTML=T.map(t=>`<div><strong>Tipo ${t+1}</strong><div class="nota">${esc(N[t].split(' · ')[1]||'')}${N[t].includes('·')?'<br>':''}${cuenta(x,t)} comunas</div><svg viewBox="0 0 ${M.ancho} ${M.alto}" role="img" aria-label="Mapa de ${esc(N[t])}">${uso(0,t)}</svg><svg class="rm" viewBox="0 0 ${M.rmAncho} ${M.rmAlto}" role="img" aria-label="Santiago, ${esc(N[t])}">${uso(1,t)}</svg></div>`).join('');
  const n=D.comunas.length, est=[0,1,2,3,4].map(j=>{const v=D.comunas.map(m=>m[j+2]), a=suma(v)/n;return [a,Math.sqrt(suma(v.map(q=>(q-a)**2))/n)]});
  $('tPerfil').innerHTML=difiere([0,1,2,3,4].map(j=>[D.variables[j],x.media[j],...est[j],j==2?q=>f(Math.exp(q)):q=>f(q*(j>2?100:1),1)]),N.map((t,i)=>`${t} (${cuenta(x,i)})`),CS)+clave('d',['1 desviación o más bajo el total','algo menor','parecido al total','algo mayor','1 desviación o más sobre el total']);
  $('destaca').innerHTML=N.map((t,i)=>`<option value="${i}">${esc(t)}</option>`).join(''); $('filtro').innerHTML='<option value="">todos</option>'+$('destaca').innerHTML;
  $('gTasas').innerHTML=D.tasas.map((t,j)=>`<div><h4>${esc(t)}</h4>${x.tasas[j].some(q=>q)?puntos([['',N.map((q,i)=>[`Tipo ${i+1}`,[x.tasas[j][i]]])]],[''],null,{d:1,ancho:62,cab:4}):'<p class="nota">Sin cifras: muy pocas comunas.</p>'}</div>`).join('');
  $('tTasas').innerHTML=tablaDe(['',...N],[...D.tasas.map((t,j)=>[t,...x.tasas[j].map(q=>q?f(q[0],1)+(q[1]==null?'':' ± '+f(q[1],1)):'–')]),['Desocupados entrevistados, ENE',...x.entrevistas[0].map(q=>f(q))],['Fuerza potencial entrevistada, ENE',...x.entrevistas[1].map(q=>f(q))],['Asalariados formales por cada 100 ocupados residentes, SII y censo',...x.formales.map(q=>f(q))],['Renta neta mensual por asalariado, UF, SII',...x.renta.map(q=>f(q,1))]]);
  const pocos=x.entrevistas[0].map((q,i)=>[q,i]).filter(q=>q[0]!=null&&q[0]<100).map(q=>`el tipo ${q[1]+1} tiene ${q[0]} desocupados entrevistados`);
  $('nTasas').textContent=`Las cifras de la ENE no se informan si el tipo tiene menos de ${D.minimo} comunas.${pocos.length?' Cuidado con la muestra: '+pocos.join('; ')+'.':''} El SII cuenta a los asalariados donde está registrada la empresa, por lo que infla las comunas con casas matrices.`;
  const R=D.ramas.map((r,j)=>[r,x.ramas[j],D.ramasTotal[j],1]);
  $('tRamas').innerHTML=difiere(R.filter(r=>Math.max(...r[1])>=5),N,CR)+claveDif('puntos',CR); $('tRamasTodas').innerHTML=difiere(R,N,CR);
  nube();lista();
}
function nube(){
  const x=s(), a=+$('ejeX').value, b=+$('ejeY').value, t=+$('destaca').value, W=760,H=440,L=56,R=14,B=392,A=12, P=D.comunas.map(m=>[val(m,a),val(m,b)]), eje=(j,i)=>{const v=P.map(p=>p[i]);if(j!=2){const m=marcas(Math.min(...v),Math.max(...v),5);return [m,q=>(q-m[0])/(m.at(-1)-m[0])]}const m=[100,1000,10000,100000,1000000];return [m,q=>(Math.log10(q)-2)/4]};
  const [mx,ex]=eje(a,0), [my,ey]=eje(b,1), X=v=>L+ex(v)*(W-L-R), Y=v=>B-ey(v)*(B-A), pt=D.comunas.map((_,i)=>i).sort((i,j)=>(x.tipo[i]==t)-(x.tipo[j]==t)), xy=P.map(p=>[X(p[0]),Y(p[1])]);
  $('nube').innerHTML=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(V[a])} y ${esc(V[b])} de cada comuna">${mx.map(v=>`<line x1="${X(v)}" x2="${X(v)}" y1="${A}" y2="${B}" stroke="var(--linea)"/><text x="${X(v)}" y="${B+17}" text-anchor="middle">${f(v)}${VU[a]}</text>`).join('')}${my.map(v=>`<line x1="${L}" x2="${W-R}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--linea)"/><text x="${L-6}" y="${Y(v)+4}" text-anchor="end">${f(v)}${VU[b]}</text>`).join('')}<text x="${(W+L)/2}" y="${H-10}" text-anchor="middle" style="font-size:13px">${esc(V[a])}${a==2?' (escala logarítmica)':''}</text>${pt.map(i=>`<circle cx="${xy[i][0].toFixed(1)}" cy="${xy[i][1].toFixed(1)}" r="4" fill="var(--${x.tipo[i]!=t?'eje':x.prob[i]>=.8?'serie':'suave'})" stroke="var(--sup)" stroke-width="1"/>`).join('')}<circle id="cerca" r="7" fill="none" stroke="var(--tinta)" stroke-width="2" visibility="hidden"/></svg><p class="nota">Vertical: ${esc(V[b])}${b==2?' (escala logarítmica)':''}. Cada punto es una comuna. En azul, las del tipo destacado; más claro si su probabilidad es menor que 0,80.</p>`;
  const g=$('nube').firstChild, o=$('cerca');
  g.onpointermove=e=>{const r=g.getBoundingClientRect(), px=(e.clientX-r.left)/r.width*W, py=(e.clientY-r.top)/r.height*H; let i=0,m=1e9; xy.forEach((p,j)=>{const d=(p[0]-px)**2+(p[1]-py)**2;if(d<m){m=d;i=j}}); if(m>900){o.setAttribute('visibility','hidden');$('globo').hidden=true;return} o.setAttribute('cx',xy[i][0]);o.setAttribute('cy',xy[i][1]);o.setAttribute('visibility','visible');globo(e,`${D.comunas[i][1]}, tipo ${x.tipo[i]+1}. ${V[a]}: ${f(P[i][0],a==2?0:1)}${VU[a]} · ${V[b]}: ${f(P[i][1],b==2?0:1)}${VU[b]}`)};
  g.onpointerleave=()=>{o.setAttribute('visibility','hidden');$('globo').hidden=true};
}
function lista(){
  const x=s(), llano=q=>q.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase(), q=llano($('busca').value.trim()), t=$('filtro').value, cab=['Comuna','Tipo','Probabilidad',...V];
  const L=D.comunas.map((m,i)=>[m[1],x.tipo[i]+1,x.prob[i],...V.map((_,j)=>val(m,j))]).filter(r=>llano(r[0]).includes(q)&&(t===''||r[1]==+t+1)).sort((a,b)=>(orden?a[orden]-b[orden]:a[0].localeCompare(b[0],'es'))*(sube?1:-1)||a[0].localeCompare(b[0],'es'));
  $('nLista').textContent=`${L.length} de ${D.comunas.length} comunas`;
  $('tLista').innerHTML='<table><thead><tr>'+cab.map((h,i)=>`<th scope="col"${i?'':' class="izq"'} aria-sort="${i!=orden?'none':sube?'ascending':'descending'}"><button data-i="${i}">${esc(h)}${VU[i-3]?', %':''}${i==orden?(sube?' ▲':' ▼'):''}</button></th>`).join('')+'</tr></thead><tbody>'+L.map(r=>`<tr><th scope="row">${esc(r[0])}</th><td>${r[1]}</td><td>${f(r[2],2)}</td>${r.slice(3).map((v,j)=>`<td>${f(v,j==2?0:1)}</td>`).join('')}</tr>`).join('')+'</tbody></table>';
  $('tLista').querySelectorAll('button').forEach(b=>b.onclick=()=>{const i=+b.dataset.i;sube=i==orden?!sube:true;orden=i;lista();$('tLista').querySelector(`[data-i="${i}"]`).focus()});
}
const pintar=()=>{comparar();solucion()};
$('pIntro').textContent=`Permite comparar 28 formas de agrupar ${D.comunas.length} comunas según pobreza, envejecimiento, tamaño y recursos municipales. Quedan fuera ${D.fuera.join(' y ')}, sin datos completos.`;
$('pRegla').textContent=`El informe usa ${D.elegida[0]} tipos con covarianza ${D.formas[D.elegida[1]]}. Es la solución más estable entre las que quedan a ${D.margen} puntos o menos del mejor BIC. Ese margen es una regla propia.`;
$('ejeX').innerHTML=$('ejeY').innerHTML=V.map((v,i)=>`<option value="${i}">${esc(v)}</option>`).join(''); $('ejeX').value=0; $('ejeY').value=4;
for(const i of ['ejeX','ejeY','destaca'])$(i).onchange=nube;
$('busca').oninput=$('filtro').onchange=lista;
radios('rTipos','k','Tipos',[1,2,3,4,5,6,7].map(q=>[q,q]),k,v=>{k=+v;pintar()});
radios('rForma','fo','Covarianza',F.map(q=>[q,may(D.formas[q])]),fo,v=>{fo=v;pintar()});
pintar();
'''

def main():
    with open(MODELOS, encoding='utf-8') as a: pagina('personas.html', 'Modelos de personas sin trabajo', PERSONAS, GUION_PERSONAS, json.load(a))
    with open(TIPOLOGIA, encoding='utf-8') as a: t = json.load(a)
    t['nombres_tipos'] = t.pop('nombres'); m = mapa()
    if sobran := {c[0] for c in t['comunas']} - set(m['comunas']): raise SystemExit(f'Comunas sin límites en el mapa: {sobran}')
    pagina('comunas.html', 'Tipología de comunas', COMUNAS, GUION_COMUNAS, {**t, 'mapa': m})

if __name__ == '__main__':
    main()
