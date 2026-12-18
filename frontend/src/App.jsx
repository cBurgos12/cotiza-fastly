import { useEffect, useMemo, useRef, useState } from 'react';

const clp = (n) => '$' + Math.round(n).toLocaleString('es-CL');
const normTxt = (s) =>
  String(s || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');

const CAT_LABELS = {
  TAB: 'Tabiquería y techos',
  OBR: 'Obra gruesa',
  MAD: 'Maderas',
  FIJ: 'Fijaciones',
  PIN: 'Pinturas',
  ELE: 'Electricidad',
  GAS: 'Gasfitería',
  HER: 'Herramientas y EPP',
};

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === 'string' ? j.detail : 'Revisa los datos ingresados.');
  return j;
}
const post = (url, body = {}) =>
  api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

const Aviso = ({ texto }) => (texto ? <p className="err" role="alert">{texto}</p> : null);

function Brand({ big = false }) {
  return (
    <span className={'logo' + (big ? ' big-logo' : '')}>
      <span className="brand-mark" aria-hidden="true">
        <svg width={big ? 22 : 18} height={big ? 22 : 18} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z" />
        </svg>
      </span>
      Cotiza Fastly
    </span>
  );
}

/* ---------- Pantalla 1: acceso ---------- */
function Login({ onOk }) {
  const [correo, setCorreo] = useState('');
  const [clave, setClave] = useState('');
  const [negocio, setNegocio] = useState('');
  const [err, setErr] = useState('');
  useEffect(() => { api('/api/negocio').then((d) => setNegocio(d.negocio)).catch(() => {}); }, []);
  async function entrar(e) {
    e.preventDefault();
    setErr('');
    try { onOk(await post('/api/login', { correo, clave })); } catch (x) { setErr(x.message); }
  }
  return (
    <form className="login bx" onSubmit={entrar}>
      <Brand big />
      <div className="sm">{negocio || 'Ferretería'} · Asistente de mostrador</div>
      <label>Correo electrónico<input type="email" value={correo} onChange={(e) => setCorreo(e.target.value)} placeholder="vendedor@local.cl" required /></label>
      <label>Contraseña<input type="password" value={clave} onChange={(e) => setClave(e.target.value)} placeholder="••••••••" required /></label>
      <Aviso texto={err} />
      <button className="btn bk" type="submit">Ingresar</button>
      <details className="sm"><summary>¿Olvidaste tu contraseña?</summary>Pídele al dueño del local que la restablezca.</details>
    </form>
  );
}

/* ---------- Indicador de pasos ---------- */
function Pasos({ actual }) {
  const lista = ['Cargar lista', 'Revisar ítems', 'Cotización lista'];
  return (
    <div className="steps" aria-label="Progreso de cotización">
      {lista.map((nombre, idx) => {
        const n = idx + 1;
        const cls = n === actual ? 'step active' : n < actual ? 'step done' : 'step';
        return (
          <div key={n} className={cls}>
            <span className="step-num">{n < actual ? '✓' : n}</span>
            <span>{nombre}</span>
          </div>
        );
      })}
    </div>
  );
}

/* ---------- Pantallas 2 y 3: ingreso y resultado de la IA ---------- */
function Nueva({ cat }) {
  const [paso, setPaso] = useState(1);
  const [cliente, setCliente] = useState('');
  const [esFoto, setEsFoto] = useState(true);
  const [archivo, setArchivo] = useState(null);
  const [consentimiento, setConsentimiento] = useState(true);
  const [texto, setTexto] = useState('');
  const [items, setItems] = useState([]);
  const [foto, setFoto] = useState(null);
  const [info, setInfo] = useState('');
  const [err, setErr] = useState('');
  const [err2, setErr2] = useState('');
  const [res, setRes] = useState(null);
  const [aviso, setAviso] = useState('');
  const [cargando, setCargando] = useState(false);
  const t0 = useRef(0);
  const vista = useMemo(() => (archivo ? URL.createObjectURL(archivo) : null), [archivo]);
  useEffect(() => () => { if (vista) URL.revokeObjectURL(vista); }, [vista]);
  const POR = useMemo(() => Object.fromEntries(cat.map((p) => [p.sku, p])), [cat]);

  async function leer() {
    setErr('');
    setCargando(true);
    t0.current = Date.now();
    try {
      const fd = new FormData();
      fd.append('cliente', cliente);
      fd.append('consentimiento', consentimiento ? 'true' : 'false');
      if (esFoto) {
        if (!archivo) throw new Error('Sube la foto de la lista o cambia a «Pegar texto».');
        if (!consentimiento) throw new Error('Marca la casilla de autorización y privacidad (Ley 21.719) antes de continuar.');
        fd.append('foto', archivo);
      } else {
        fd.append('texto', texto);
      }
      const r = await api('/api/leer', { method: 'POST', body: fd });
      setItems(r.items.map((x) => ({ ...x, sku_ia: x.sku, filtro: '' })));
      setFoto(r.foto);
      setInfo(`Leída en ${r.segundos} s (${r.modo}).`);
      setAviso(r.aviso);
      setPaso(2);
    } catch (e) { setErr(e.message); } finally { setCargando(false); }
  }

  const cambiar = (i, campos) => setItems((v) => v.map((x, j) => (j === i ? { ...x, ...campos } : x)));
  const total = items.reduce((s, it) => s + (POR[it.sku]?.precio || 0) * (Number(it.cantidad) || 0), 0);
  const pendientes = items.filter((it) => it.revisar).length;

  async function confirmar() {
    setErr2('');
    try {
      const r = await post('/api/cotizaciones', {
        cliente, foto, segundos: (Date.now() - t0.current) / 1000,
        items: items.map(({ texto, sku, cantidad, sku_ia, sku_base }) => ({ texto, sku, cantidad: Number(cantidad), sku_ia, sku_base })),
      });
      setRes({ ...r, aviso: '' });
      setPaso(3);
    } catch (e) { setErr2(e.message); }
  }

  async function marcarEnviada(despues) {
    await post(`/api/cotizaciones/${res.id}/enviada`).catch(() => {});
    setRes((r) => ({ ...r, aviso: despues }));
  }
  const copiar = () => navigator.clipboard.writeText(res.texto).then(() => marcarEnviada('Cotización copiada al portapapeles.'),
    () => setRes((r) => ({ ...r, aviso: 'No pude copiar: selecciona el texto y cópialo a mano.' })));
  const descargar = () => { marcarEnviada('Cotización marcada como enviada.'); window.print(); };
  const otra = () => { setItems([]); setArchivo(null); setTexto(''); setCliente(''); setRes(null); setPaso(1); };

  if (paso === 3) {
    return (
      <section>
        <Pasos actual={3} />
        <h1>Cotización lista</h1>
        <div id="cotizacion-box">
          <div className="print-header">
            <Brand />
          </div>
          <pre id="cotizacion">{res.texto}</pre>
        </div>
        <div className="row">
          <span style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <button className="btn" onClick={copiar}>Copiar para WhatsApp</button>
            <button className="btn" onClick={descargar}>Descargar PDF</button>
          </span>
          <button className="btn bk" onClick={otra}>Nueva cotización</button>
        </div>
        {res.aviso && <p className="sm" style={{ marginTop: 12 }} role="status">{res.aviso}</p>}
      </section>
    );
  }

  if (paso === 2) {
    return (
      <section>
        <Pasos actual={2} />
        <h1>Revisa la lista leída</h1>
        <p className="sm">{info} {aviso} Los ítems resaltados en ámbar necesitan revisión del vendedor. Usa el buscador de cada fila para filtrar el catálogo ({cat.length} productos).</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Dice la lista</th><th>Producto sugerido</th><th>Cant.</th><th>Confianza</th><th className="r">Subtotal</th><th /></tr></thead>
            <tbody>
              {items.map((it, i) => {
                const sug = it.alternativas || [];
                const pct = it.confianza != null ? Math.round(it.confianza * 100) : null;
                const qNorm = normTxt(it.filtro || '').trim();
                const filtrados = qNorm
                  ? cat.filter((c) => normTxt(`${c.sku} ${c.nombre} ${c.unidad}`).includes(qNorm))
                  : cat.filter((c) => !sug.includes(c.sku));
                const prodActual = POR[it.sku];
                const mostrarActualAparte = qNorm && prodActual && !filtrados.some((c) => c.sku === prodActual.sku);
                return (
                  <tr key={i} className={it.revisar ? 'rev' : ''}>
                    <td>
                      <strong>{it.texto}</strong>
                      <div className="sm">{[it.producto, it.unidad, it.medida].filter(Boolean).join(' · ')}</div>
                    </td>
                    <td style={{ minWidth: 270 }}>
                      <input
                        type="search"
                        className="row-search"
                        value={it.filtro || ''}
                        placeholder="Buscar en catálogo por nombre o SKU…"
                        aria-label={`Buscar producto para la fila ${i + 1}`}
                        onChange={(e) => cambiar(i, { filtro: e.target.value })}
                      />
                      <select aria-label={`Producto de la fila ${i + 1}`} value={it.sku}
                        onChange={(e) => cambiar(i, { sku: e.target.value, revisar: false })}>
                        {!it.sku && <option value="">Elegir producto…</option>}
                        {mostrarActualAparte && (
                          <optgroup label="Seleccionado actualmente">
                            <option value={prodActual.sku}>{prodActual.nombre} ({prodActual.unidad}) · {clp(prodActual.precio)}</option>
                          </optgroup>
                        )}
                        {!qNorm && sug.length > 0 && (
                          <optgroup label="Sugeridos por IA">
                            {sug.map((s) => POR[s] && (
                              <option key={s} value={s}>{POR[s].nombre} ({POR[s].unidad}) · {clp(POR[s].precio)}</option>
                            ))}
                          </optgroup>
                        )}
                        <optgroup label={qNorm ? `Resultados (${filtrados.length})` : `Resto del catálogo (${filtrados.length})`}>
                          {filtrados.length === 0 ? (
                            <option value="" disabled>Sin coincidencias para «{it.filtro}»</option>
                          ) : (
                            filtrados.map((c) => (
                              <option key={c.sku} value={c.sku}>{c.sku} · {c.nombre} ({c.unidad}) · {clp(c.precio)}</option>
                            ))
                          )}
                        </optgroup>
                      </select>
                    </td>
                    <td>
                      <div className="qty-wrap">
                        <input type="number" min="0" step="any" value={it.cantidad} style={{ width: 78 }}
                          aria-label={`Cantidad de la fila ${i + 1}`} onChange={(e) => cambiar(i, { cantidad: e.target.value, revisar: false })} />
                        {prodActual?.unidad && <span className="unit-tag">{prodActual.unidad}</span>}
                      </div>
                    </td>
                    <td>
                      <span className={'badge ' + (it.revisar ? 'badge-warn' : pct != null ? 'badge-ok' : 'badge-neutral')}>
                        {pct != null ? `${pct}%` : 'Manual'}
                      </span>
                      {it.revisar && (
                        <div style={{ marginTop: 4 }}>
                          <button className="link" style={{ fontSize: 12.5 }} onClick={() => cambiar(i, { revisar: false })}>Confirmar ítem</button>
                        </div>
                      )}
                    </td>
                    <td className="r"><strong>{clp((prodActual?.precio || 0) * (Number(it.cantidad) || 0))}</strong></td>
                    <td><button className="btn btn-ghost-danger" aria-label={`Quitar la fila ${i + 1}`} onClick={() => setItems(items.filter((_, j) => j !== i))}>Quitar</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="row">
          <button className="btn" onClick={() => setItems([...items, { texto: '(agregado a mano)', sku: '', cantidad: 1, confianza: null, revisar: true, filtro: '' }])}>+ Agregar ítem</button>
          <div className="total-box">Total: {clp(total)}</div>
        </div>
        {pendientes > 0 && <p className="sm" style={{ marginTop: 10 }}>{pendientes} ítem(s) necesitan revisión antes de crear la cotización.</p>}
        <Aviso texto={err2} />
        <div className="row">
          <button className="btn" onClick={() => setPaso(1)}>Volver</button>
          <button className="btn bk" disabled={pendientes > 0} onClick={confirmar}>Confirmar y crear cotización</button>
        </div>
      </section>
    );
  }

  return (
    <section>
      <Pasos actual={1} />
      <h1>Nueva cotización</h1>
      <label>Cliente<input value={cliente} onChange={(e) => setCliente(e.target.value)} placeholder="Ej: Pedro Soto (maestro)" /></label>
      <div className="tabs">
        <button className={'btn' + (esFoto ? ' bk' : '')} onClick={() => setEsFoto(true)}>Foto de lista</button>
        <button className={'btn' + (!esFoto ? ' bk' : '')} onClick={() => setEsFoto(false)}>Pegar texto</button>
      </div>
      {esFoto ? (
        <div>
          <label className="drop">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
              <polyline points="17 8 12 3 7 8" />
              <line x1="12" y1="3" x2="12" y2="15" />
            </svg>
            <span>{archivo ? archivo.name : 'Toca o haz clic para subir la foto de la lista'}</span>
            <span className="sm">Formatos JPG o PNG · Se borra automáticamente a los 30 días</span>
            <input type="file" accept="image/*" onChange={(e) => setArchivo(e.target.files[0] || null)} />
          </label>
          {vista && <img className="vista" src={vista} alt="Vista previa de la lista" />}
          <label className="consent-check">
            <input type="checkbox" checked={consentimiento} onChange={(e) => setConsentimiento(e.target.checked)} />
            <span><strong>Consentimiento y privacidad (Ley 21.719):</strong> Confirmo que la imagen cuenta con autorización de uso y que se taparon o no aparecen datos personales de terceros (teléfono, RUT o dirección). El modelo de IA corre localmente y la foto se elimina a los 30 días.</span>
          </label>
        </div>
      ) : (
        <label>Texto de la lista (WhatsApp o notas)
          <textarea rows="6" value={texto} onChange={(e) => setTexto(e.target.value)} placeholder={'5 volcanitas de 10\n2 sacos de cemento\nperfiles y tornillos para yeso cartón'} />
        </label>
      )}
      <Aviso texto={err} />
      <button className="btn bk" onClick={leer} disabled={cargando}>{cargando ? 'Leyendo con IA…' : 'Leer lista con IA'}</button>
    </section>
  );
}

/* ---------- Pantalla 4: catálogo de mostrador ---------- */
function Catalogo({ cat }) {
  const [q, setQ] = useState('');
  const [prefijo, setPrefijo] = useState('TODOS');
  const prefijos = useMemo(() => {
    const set = new Set(cat.map((p) => (p.sku || '').split('-')[0]).filter(Boolean));
    return ['TODOS', ...Array.from(set)];
  }, [cat]);
  const filtrados = useMemo(() => {
    const qn = normTxt(q).trim();
    return cat.filter((p) => {
      if (prefijo !== 'TODOS' && !(p.sku || '').startsWith(prefijo + '-')) return false;
      if (!qn) return true;
      return normTxt(`${p.sku} ${p.nombre} ${p.unidad}`).includes(qn);
    });
  }, [cat, q, prefijo]);

  return (
    <section>
      <h1>Catálogo del local</h1>
      <div className="toolbar">
        <label>Buscar producto
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ej: volcanita, cemento, pino, TAB-001…" />
        </label>
        <span className="sm">Mostrando <strong>{filtrados.length}</strong> de {cat.length} productos</span>
      </div>
      <div className="cat-chips" role="group" aria-label="Filtrar por categoría">
        {prefijos.map((pr) => (
          <button key={pr} type="button" className={'chip-btn' + (prefijo === pr ? ' on' : '')} onClick={() => setPrefijo(pr)}>
            {pr === 'TODOS' ? 'Todos' : (CAT_LABELS[pr] || pr)}
          </button>
        ))}
      </div>
      {filtrados.length === 0 ? (
        <p className="sm" style={{ marginTop: 16 }}>No hay productos que coincidan con «{q}».</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Código</th><th>Producto</th><th>Unidad</th><th className="r">Precio</th></tr></thead>
            <tbody>
              {filtrados.map((p) => (
                <tr key={p.sku}>
                  <td><span className="sku-code">{p.sku}</span></td>
                  <td>{p.nombre}</td>
                  <td><span className="badge badge-neutral">{p.unidad || 'unidad'}</span></td>
                  <td className="r"><strong>{clp(p.precio)}</strong></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="sm" style={{ marginBottom: 0 }}>Consulta interna para el vendedor de mostrador. Los precios corresponden a <code>catalogo.csv</code>.</p>
    </section>
  );
}

/* ---------- Pantalla 5: historial ---------- */
function Historial({ activa }) {
  const [q, setQ] = useState('');
  const [filas, setFilas] = useState([]);
  const [detalle, setDetalle] = useState(null);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    if (activa) api('/api/cotizaciones?q=' + encodeURIComponent(q)).then(setFilas).catch(() => setFilas([]));
  }, [activa, q]);

  async function abrir(id) {
    setMsg('');
    try {
      setDetalle(await api(`/api/cotizaciones/${id}`));
    } catch (e) {
      setMsg(e.message);
    }
  }

  const copiarDetalle = () =>
    navigator.clipboard.writeText(detalle.texto).then(
      () => setMsg('Cotización copiada al portapapeles.'),
      () => setMsg('No pude copiar: selecciona el texto manualmente.')
    );

  return (
    <section>
      <h1>Historial de cotizaciones</h1>
      <label>Buscar<input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por cliente o N° de cotización" /></label>
      {detalle && (
        <div className="detail-card">
          <div className="row" style={{ marginTop: 0, marginBottom: 10 }}>
            <strong>Cotización #{String(detalle.id).padStart(4, '0')} · {detalle.cliente}</strong>
            <button className="btn" onClick={() => setDetalle(null)}>Cerrar</button>
          </div>
          <div id="cotizacion-box">
            <div className="print-header"><Brand /></div>
            <pre id="cotizacion">{detalle.texto}</pre>
          </div>
          <div className="row">
            <span style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <button className="btn bk" onClick={copiarDetalle}>Copiar para WhatsApp</button>
              <button className="btn" onClick={() => window.print()}>Descargar PDF</button>
            </span>
            {msg && <span className="sm" role="status">{msg}</span>}
          </div>
        </div>
      )}
      {filas.length === 0 ? <p className="sm">No hay cotizaciones registradas todavía. Crea una en «Nueva cotización».</p> : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>N°</th><th>Fecha</th><th>Cliente</th><th>Ítems</th><th className="r">Total</th><th>Tiempo</th><th>Estado</th><th /></tr></thead>
            <tbody>
              {filas.map((c) => (
                <tr key={c.id}>
                  <td><strong>#{String(c.id).padStart(4, '0')}</strong></td>
                  <td>{c.fecha}</td>
                  <td>{c.cliente}</td>
                  <td>{c.n}</td>
                  <td className="r"><strong>{clp(c.total)}</strong></td>
                  <td>{(c.segundos / 60).toFixed(1)} min</td>
                  <td>
                    <span className={'badge ' + (c.estado === 'Enviada' ? 'badge-ok' : 'badge-neutral')}>
                      {c.estado}
                    </span>
                  </td>
                  <td><button className="btn" style={{ padding: '6px 12px', fontSize: 13 }} onClick={() => abrir(c.id)}>Ver / Copiar</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/* ---------- Pantalla 6: métricas y monitoreo MLOps (solo el dueño) ---------- */
function Metricas({ activa }) {
  const [m, setM] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { if (activa) api('/api/metricas').then(setM).catch((e) => setErr(e.message)); }, [activa]);
  if (err) return <Aviso texto={err} />;
  if (!m) return null;
  const mx = Math.max(m.linea_base_min, m.mediana_min || 0, 1);
  const v = (x) => (x == null ? '—' : x);
  const logs = m.ultimos_logs || [];
  return (
    <section>
      <h1>Métricas y monitoreo IA</h1>
      {!m.cotizaciones ? (
        <p className="sm">Aún no hay cotizaciones confirmadas. Crea una en «Nueva cotización» para ver los indicadores de desempeño.</p>
      ) : (
        <>
          <div className="stat-grid">
            <div className="stat">
              <div className="sm">Tiempo mediano por cotización</div>
              <div className="big">{v(m.mediana_min)} min</div>
              <div className="barra"><span>Línea base</span><div className="g" style={{ width: `${(100 * m.linea_base_min) / mx}%`, height: 14 }} /><span>{m.linea_base_min}m</span></div>
              <div className="barra"><span>Con Cotiza Fastly</span><div className="neg" style={{ width: `${(100 * (m.mediana_min || 0)) / mx}%`, height: 14 }} /><span>{v(m.mediana_min)}m</span></div>
              <p className="sm" style={{ marginBottom: 0, marginTop: 12 }}>Meta: {m.meta_min} min o menos</p>
            </div>
            <div className="stat">
              <div className="sm">Ítems correctos a la primera (IA)</div>
              <div className="big">{v(m.acierto_ia)}%</div>
              <p className="sm" style={{ marginBottom: 6 }}>Meta: <strong>{m.meta_acierto}% o más</strong></p>
              <p className="sm" style={{ margin: 0 }}>
                Línea base sin IA (RapidFuzz): <strong>{v(m.acierto_base)}%</strong><br />
                El vendedor corrigió {m.corregidos} de {m.items} ítems ({m.cotizaciones} cotizaciones).
              </p>
            </div>
          </div>
        </>
      )}

      <h2 className="sub-title">Monitoreo operacional (Logs de detecciones)</h2>
      <div className="kpi-strip">
        <div className="kpi-mini"><div className="sm">Lecturas totales</div><div className="val">{m.lecturas ?? 0}</div></div>
        <div className="kpi-mini"><div className="sm">Latencia mediana IA</div><div className="val">{m.latencia_mediana_s != null ? `${m.latencia_mediana_s} s` : '—'}</div></div>
        <div className="kpi-mini"><div className="sm">Confianza promedio</div><div className="val">{m.confianza_prom_pct != null ? `${m.confianza_prom_pct}%` : '—'}</div></div>
        <div className="kpi-mini"><div className="sm">Fallos de lectura</div><div className="val">{m.errores_ia ?? 0}</div></div>
      </div>

      {logs.length === 0 ? (
        <p className="sm">Sin lecturas registradas todavía.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead><tr><th>Fecha</th><th>Canal</th><th>Modo</th><th>Modelo</th><th>Ítems</th><th>Revisar</th><th>Conf. prom.</th><th>Latencia</th><th>Estado</th></tr></thead>
            <tbody>
              {logs.map((l) => (
                <tr key={l.id}>
                  <td>{l.fecha}</td>
                  <td>{l.canal}</td>
                  <td>{l.modo}</td>
                  <td className="sm">{l.modelo}</td>
                  <td>{l.total_items}</td>
                  <td>{l.items_revisar}</td>
                  <td>{l.confianza_prom != null ? `${l.confianza_prom}%` : '—'}</td>
                  <td>{l.segundos} s</td>
                  <td><span className={'badge ' + (l.estado === 'ok' ? 'badge-ok' : 'badge-warn')}>{l.estado}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default function App() {
  const [yo, setYo] = useState(undefined);
  const [vista, setVista] = useState('nueva');
  const [cat, setCat] = useState([]);
  const [estado, setEstado] = useState({ texto: '', ok: false });
  useEffect(() => { api('/api/yo').then(setYo).catch(() => setYo(null)); }, []);
  useEffect(() => {
    if (!yo) return;
    api('/api/catalogo').then(setCat).catch(() => setCat([]));
    api('/api/estado').then((s) => setEstado({
      ok: Boolean(s.ia),
      texto: s.ia
        ? `IA activa: ${s.modelo}${s.embed ? ' + embeddings' : ' (sin embeddings)'}`
        : 'Sin IA: activa LM Studio',
    })).catch(() => setEstado({ texto: '', ok: false }));
  }, [yo]);
  if (yo === undefined) return <main><p className="sm">Cargando…</p></main>;
  if (!yo) return <Login onOk={setYo} />;
  const salir = async () => { await post('/api/logout'); setYo(null); setVista('nueva'); };
  const dueno = yo.rol === 'dueño';
  const nav = [
    ['nueva', 'Nueva cotización'],
    ['cat', 'Catálogo'],
    ['hist', 'Historial'],
    ...(dueno ? [['met', 'Métricas']] : []),
  ];
  return (
    <>
      <header>
        <Brand />
        <nav>{nav.map(([k, t]) => <button key={k} className={vista === k ? 'on' : ''} onClick={() => setVista(k)}>{t}</button>)}</nav>
        {estado.texto && (
          <span className={'status-chip ' + (estado.ok ? 'ok' : 'warn')}>
            <span className="dot" />
            {estado.texto}
          </span>
        )}
        <span className="sm">{yo.nombre} · <button className="link" onClick={salir}>Salir</button></span>
      </header>
      <main>
        <div hidden={vista !== 'nueva'}><Nueva cat={cat} /></div>
        <div hidden={vista !== 'cat'}><Catalogo cat={cat} /></div>
        <div hidden={vista !== 'hist'}><Historial activa={vista === 'hist'} /></div>
        {dueno && <div hidden={vista !== 'met'}><Metricas activa={vista === 'met'} /></div>}
      </main>
    </>
  );
}
