"""Cotiza Fastly - servidor FastAPI. Ejecutar: uvicorn main:app --port 8000"""
import base64, csv, hashlib, hmac, json, os, secrets, statistics, time, uuid
from contextlib import asynccontextmanager
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine, inspect, or_, text
from sqlalchemy.orm import Session, declarative_base, sessionmaker
from starlette.middleware.sessions import SessionMiddleware

import ia

BASE = Path(__file__).parent
UPLOADS = BASE / "uploads"; UPLOADS.mkdir(exist_ok=True)
DIST = BASE / "frontend" / "dist"
NEGOCIO = os.getenv("NEGOCIO", "Ferretería Los Aromos")
CLAVE_INICIAL = os.getenv("CLAVE_INICIAL", "cotiza2026")
LINEA_BASE_MIN = float(os.getenv("LINEA_BASE_MIN", "20"))   # estimación de partida: reemplazar con la medición propia
META_MIN, META_ACIERTO = 10, 85
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'cotiza.db'}")  # o postgresql+psycopg2://...

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
Local = sessionmaker(bind=engine, autoflush=False)
Base = declarative_base()

class Usuario(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True); correo = Column(String, unique=True)
    nombre = Column(String); rol = Column(String); clave = Column(String)

class Producto(Base):
    __tablename__ = "productos"
    id = Column(Integer, primary_key=True); sku = Column(String, unique=True)
    nombre = Column(String); unidad = Column(String, default="unidad"); precio = Column(Integer)

class Cotizacion(Base):
    __tablename__ = "cotizaciones"
    id = Column(Integer, primary_key=True); fecha = Column(DateTime, default=datetime.now)
    cliente = Column(String); total = Column(Integer); segundos = Column(Float)
    estado = Column(String, default="Borrador"); foto = Column(String, nullable=True)
    items = Column(Text); usuario_id = Column(Integer)

class LogDeteccion(Base):
    __tablename__ = "logs_detecciones"
    id = Column(Integer, primary_key=True); fecha = Column(DateTime, default=datetime.now)
    usuario_id = Column(Integer); canal = Column(String); modo = Column(String)
    modelo_chat = Column(String, nullable=True); modelo_embed = Column(String, nullable=True)
    segundos = Column(Float); total_items = Column(Integer, default=0)
    items_revisar = Column(Integer, default=0); confianza_prom = Column(Float, nullable=True)
    estado = Column(String, default="ok"); detalle = Column(String, nullable=True)

CAT = []  # catálogo en memoria: [{sku, nombre, unidad, precio, n}]

def hashear(clave):
    sal = secrets.token_hex(8)
    return sal + "$" + hashlib.pbkdf2_hmac("sha256", clave.encode(), sal.encode(), 200_000).hex()

def verificar(clave, guardada):
    sal, h = guardada.split("$")
    return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", clave.encode(), sal.encode(), 200_000).hex(), h)

def purgar_fotos(dias=30):
    limite = time.time() - dias * 86400
    for f in UPLOADS.glob("*.jpg"):
        if f.stat().st_mtime < limite:
            f.unlink()

def formatear_cotizacion(cid, cliente, items, total):
    lineas = [f"Cotización N° {cid:04d} - {cliente}"] + [
        f"- {i['cantidad']:g} {i.get('unidad') or 'x'} {i['nombre']}: {clp(i['subtotal'])}"
        if i.get("unidad") else f"- {i['cantidad']:g} x {i['nombre']}: {clp(i['subtotal'])}"
        for i in items
    ] + [f"Total: {clp(total)}"]
    return "\n".join(lineas)

def registrar_log(db: Session, **datos):
    try:
        db.add(LogDeteccion(**datos))
        db.commit()
    except Exception:
        db.rollback()

def iniciar():
    Base.metadata.create_all(engine)
    cols = [c["name"] for c in inspect(engine).get_columns("productos")]
    if "unidad" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE productos ADD COLUMN unidad VARCHAR DEFAULT 'unidad'"))
    with Local() as db:
        if not db.query(Usuario).count():
            for correo, nombre, rol in (("dueno@losaromos.cl", "Dueño del local", "dueño"),
                                        ("vendedor@losaromos.cl", "M. Rojas", "vendedor")):
                db.add(Usuario(correo=correo, nombre=nombre, rol=rol, clave=hashear(CLAVE_INICIAL)))
            print(f"Usuarios creados: dueno@losaromos.cl y vendedor@losaromos.cl, clave inicial: {CLAVE_INICIAL}")
        if not db.query(Producto).count():
            with open(BASE / "catalogo.csv", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    db.add(Producto(
                        sku=r["sku"],
                        nombre=r["nombre"],
                        unidad=(r.get("unidad") or "unidad").strip(),
                        precio=int(r["precio"]),
                    ))
        db.commit()
        CAT[:] = [{"sku": p.sku, "nombre": p.nombre, "unidad": p.unidad or "unidad",
                   "precio": p.precio, "n": ia.norm(p.nombre)}
                  for p in db.query(Producto).order_by(Producto.id)]
    purgar_fotos()

@asynccontextmanager
async def lifespan(app):
    iniciar()
    yield

app = FastAPI(title="Cotiza Fastly", lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=os.getenv("SECRET_KEY", "cambia-esta-clave"), same_site="lax", max_age=43200)

def get_db():
    with Local() as db:
        yield db

def usuario(request: Request, db: Session = Depends(get_db)):
    uid = request.session.get("uid")
    u = db.get(Usuario, uid) if uid else None
    if not u:
        raise HTTPException(401, "Inicia sesión para continuar.")
    return u

def clp(n):
    return "$" + f"{round(n):,}".replace(",", ".")

# ---------- acceso ----------
class Credenciales(BaseModel):
    correo: str
    clave: str

@app.get("/api/negocio")
def negocio():
    return {"negocio": NEGOCIO}

@app.post("/api/login")
def login(c: Credenciales, request: Request, db: Session = Depends(get_db)):
    u = db.query(Usuario).filter(Usuario.correo == c.correo.strip().lower()).first()
    if not u or not verificar(c.clave, u.clave):
        raise HTTPException(401, "Correo o contraseña incorrectos.")
    request.session["uid"] = u.id
    return {"nombre": u.nombre, "rol": u.rol}

@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}

@app.get("/api/yo")
def yo(u: Usuario = Depends(usuario)):
    return {"nombre": u.nombre, "rol": u.rol}

@app.get("/api/estado")
def estado(u: Usuario = Depends(usuario)):
    chat, emb = ia.modelos()
    return {"ia": bool(chat), "modelo": chat, "embed": emb, "catalogo": len(CAT)}

@app.get("/api/catalogo")
def catalogo(u: Usuario = Depends(usuario)):
    return [{"sku": p["sku"], "nombre": p["nombre"], "unidad": p["unidad"], "precio": p["precio"]} for p in CAT]

# ---------- leer la lista ----------
def preparar_foto(foto: UploadFile):
    try:
        img = ImageOps.exif_transpose(Image.open(foto.file)).convert("RGB")
    except Exception:
        raise HTTPException(400, "No pude abrir la imagen. Prueba con un JPG o PNG.")
    img.thumbnail((1400, 1400))
    buf = BytesIO(); img.save(buf, "JPEG", quality=85)
    nombre = uuid.uuid4().hex + ".jpg"
    (UPLOADS / nombre).write_bytes(buf.getvalue())
    return nombre, "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()

@app.post("/api/leer")
def leer(cliente: str = Form(""), texto: str = Form(""), consentimiento: str = Form("true"),
         foto: Optional[UploadFile] = File(None), u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    t0 = time.time(); texto = texto.strip(); purgar_fotos()
    canal = "foto" if foto else "texto"
    if foto and consentimiento.strip().lower() not in ("true", "1", "si", "on"):
        raise HTTPException(400, "Confirma la casilla de autorización y resguardo de datos (Ley 21.719) antes de subir una foto.")
    nombre, data_url = preparar_foto(foto) if foto else (None, "")
    if not texto and not data_url:
        raise HTTPException(400, "Sube una foto o pega el texto de la lista.")
    chat, emb = ia.modelos()
    modo, aviso = "IA", ""
    try:
        if not chat:
            raise RuntimeError("LM Studio no responde")
        filas = ia.leer_con_ia(texto, data_url, chat)
    except Exception as e:
        if data_url:
            registrar_log(db, usuario_id=u.id, canal=canal, modo="IA", modelo_chat=chat, modelo_embed=emb,
                          segundos=round(time.time() - t0, 1), estado="error", detalle=str(e)[:200])
            raise HTTPException(400, f"No se pudo leer la foto con la IA ({str(e)[:120]}). Revisa que LM Studio tenga "
                                     "el servidor activo y un modelo con visión (ej. Qwen2.5-VL o Gemma 3), o pega el texto.")
        filas, modo, aviso = ia.leer_simple(texto), "sin IA", "No se usó la IA: la lista se separó con reglas simples."
    if not filas:
        registrar_log(db, usuario_id=u.id, canal=canal, modo=modo, modelo_chat=chat, modelo_embed=emb,
                      segundos=round(time.time() - t0, 1), estado="vacio", detalle="Sin ítems detectados")
        raise HTTPException(400, "No encontré ítems en la lista. Prueba con otra foto o pega el texto.")
    if modo == "IA" and not emb:
        aviso = "Sin modelo de embeddings en LM Studio: se emparejó con búsqueda difusa (RapidFuzz)."
    try:
        match = ia.emparejar(filas, CAT, emb if modo == "IA" else None)
    except Exception:
        match, aviso = ia.emparejar(filas, CAT, None), "Falló el modelo de embeddings: se usó búsqueda difusa."
    items = [{**f, "cantidad": f["cantidad"] if f["cantidad"] is not None else 1, **m,
              "revisar": m["confianza"] < ia.UMBRAL or f["cantidad"] is None} for f, m in zip(filas, match)]
    dur = round(time.time() - t0, 1)
    conf_prom = round(sum(i["confianza"] for i in items) / len(items), 2) if items else None
    registrar_log(db, usuario_id=u.id, canal=canal, modo=modo, modelo_chat=chat, modelo_embed=emb,
                  segundos=dur, total_items=len(items), items_revisar=sum(1 for i in items if i["revisar"]),
                  confianza_prom=conf_prom, estado="ok", detalle=aviso[:200] if aviso else None)
    return {"items": items, "modo": modo, "aviso": aviso, "foto": nombre, "segundos": dur}

# ---------- cotizaciones ----------
class ItemIn(BaseModel):
    texto: str = ""
    sku: str
    cantidad: float
    sku_ia: Optional[str] = None
    sku_base: Optional[str] = None

class CotizacionIn(BaseModel):
    cliente: str = ""
    segundos: float = 0
    foto: Optional[str] = None
    items: List[ItemIn]

@app.post("/api/cotizaciones")
def guardar(c: CotizacionIn, u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    por_sku = {p["sku"]: p for p in CAT}
    items, total = [], 0
    for it in c.items:
        p = por_sku.get(it.sku)
        if not p:
            raise HTTPException(400, "Falta elegir el producto en una fila.")
        if it.cantidad <= 0:
            raise HTTPException(400, "Revisa las cantidades: deben ser mayores que 0.")
        sub = round(p["precio"] * it.cantidad); total += sub
        items.append({"texto": it.texto[:200], "sku": p["sku"], "nombre": p["nombre"], "unidad": p["unidad"],
                      "cantidad": it.cantidad, "subtotal": sub, "sku_ia": it.sku_ia, "sku_base": it.sku_base})
    if not items:
        raise HTTPException(400, "La cotización no tiene ítems.")
    cliente = c.cliente.strip() or "Sin nombre"
    cot = Cotizacion(cliente=cliente, total=total, segundos=c.segundos, items=json.dumps(items),
                     foto=c.foto, usuario_id=u.id)
    db.add(cot); db.commit()
    return {"id": cot.id, "total": total, "texto": formatear_cotizacion(cot.id, cliente, items, total)}

@app.post("/api/cotizaciones/{cid}/enviada")
def enviada(cid: int, u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    cot = db.get(Cotizacion, cid)
    if not cot:
        raise HTTPException(404, "No existe esa cotización.")
    cot.estado = "Enviada"; db.commit()
    return {"ok": True}

@app.get("/api/cotizaciones")
def historial(q: str = "", u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    consulta = db.query(Cotizacion).order_by(Cotizacion.id.desc())
    q = q.strip()
    if q:
        consulta = consulta.filter(or_(Cotizacion.cliente.ilike(f"%{q}%"),
                                       Cotizacion.id == int(q) if q.isdigit() else False))
    return [{"id": c.id, "fecha": c.fecha.strftime("%d-%m-%Y"), "cliente": c.cliente, "n": len(json.loads(c.items)),
             "total": c.total, "segundos": c.segundos, "estado": c.estado} for c in consulta.limit(100)]

@app.get("/api/cotizaciones/{cid}")
def detalle_cotizacion(cid: int, u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    cot = db.get(Cotizacion, cid)
    if not cot:
        raise HTTPException(404, "No existe esa cotización.")
    items = json.loads(cot.items)
    return {"id": cot.id, "fecha": cot.fecha.strftime("%d-%m-%Y"), "cliente": cot.cliente,
            "total": cot.total, "estado": cot.estado, "items": items,
            "texto": formatear_cotizacion(cot.id, cot.cliente, items, cot.total)}

@app.get("/api/logs")
def logs(u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    if u.rol != "dueño":
        raise HTTPException(403, "Los logs de detección son solo para el dueño del local.")
    filas = db.query(LogDeteccion).order_by(LogDeteccion.id.desc()).limit(50).all()
    return [{
        "id": l.id, "fecha": l.fecha.strftime("%d-%m-%Y %H:%M"), "canal": l.canal, "modo": l.modo,
        "modelo_chat": l.modelo_chat or "—", "modelo_embed": l.modelo_embed or "—",
        "segundos": l.segundos, "total_items": l.total_items, "items_revisar": l.items_revisar,
        "confianza_prom": round(l.confianza_prom * 100) if l.confianza_prom is not None else None,
        "estado": l.estado, "detalle": l.detalle or "",
    } for l in filas]

@app.get("/api/metricas")
def metricas(u: Usuario = Depends(usuario), db: Session = Depends(get_db)):
    if u.rol != "dueño":
        raise HTTPException(403, "Las métricas son solo para el dueño del local.")
    cots = db.query(Cotizacion).all()
    segs = [c.segundos for c in cots if c.segundos]
    tot = ok_ia = ok_base = 0
    for c in cots:
        for it in json.loads(c.items):
            if it.get("sku_ia"):
                tot += 1; ok_ia += it["sku_ia"] == it["sku"]; ok_base += it.get("sku_base") == it["sku"]
    pct = lambda a: round(100 * a / tot) if tot else None

    todos_logs = db.query(LogDeteccion).order_by(LogDeteccion.id.desc()).all()
    logs_ok = [l for l in todos_logs if l.estado == "ok"]
    confs = [l.confianza_prom for l in logs_ok if l.confianza_prom is not None]
    lats = [l.segundos for l in logs_ok if l.segundos is not None]
    ultimos = [{
        "id": l.id, "fecha": l.fecha.strftime("%d-%m %H:%M"), "canal": l.canal, "modo": l.modo,
        "modelo": l.modelo_chat or "Sin IA", "segundos": l.segundos, "total_items": l.total_items,
        "items_revisar": l.items_revisar,
        "confianza_prom": round(l.confianza_prom * 100) if l.confianza_prom is not None else None,
        "estado": l.estado,
    } for l in todos_logs[:15]]

    return {
        "cotizaciones": len(cots),
        "mediana_min": round(statistics.median(segs) / 60, 1) if segs else None,
        "items": tot, "acierto_ia": pct(ok_ia), "acierto_base": pct(ok_base), "corregidos": tot - ok_ia,
        "linea_base_min": LINEA_BASE_MIN, "meta_min": META_MIN, "meta_acierto": META_ACIERTO,
        "lecturas": len(todos_logs),
        "latencia_mediana_s": round(statistics.median(lats), 1) if lats else None,
        "confianza_prom_pct": round(100 * sum(confs) / len(confs)) if confs else None,
        "errores_ia": sum(1 for l in todos_logs if l.estado != "ok"),
        "ultimos_logs": ultimos,
    }

# ---------- web (React compilado) ----------
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="web")
else:
    @app.get("/")
    def sin_web():
        return JSONResponse({"mensaje": "Falta compilar la web: en la carpeta frontend ejecuta npm install y npm run build."})
