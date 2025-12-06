# server.py
# server.py (versión mínima, pega tal cual)
import datetime
from urllib.parse import quote_plus
from flask import Flask, request, jsonify
from flask_cors import CORS
from pymongo import MongoClient
from pymongo.server_api import ServerApi
from bson.objectid import ObjectId
import bcrypt
import jwt
import datetime
from dotenv import load_dotenv
import os

app = Flask(__name__)
CORS(app)

# ----------------------
# Conexión (URI pegada directamente)
# ----------------------
raw_pass = "Emigeniovk2020"                  # tu contraseña (la que usaste)
safe_pass = quote_plus(raw_pass)
uri = f"mongodb+srv://emigeniovk_db_user:{safe_pass}@clustermunicipal.vn9e07y.mongodb.net/municipal_db?retryWrites=true&w=majority&appName=ClusterMunicipal"

client = MongoClient(uri, server_api=ServerApi('1'))

# probar conexión (fallará la ejecución si no conecta)
try:
    client.admin.command('ping')
except Exception as e:
    raise SystemExit(f"ERROR: no se pudo conectar a MongoDB Atlas: {e}")

db = client["municipal_db"]
requests_col = db["requests"]
payments_col = db["payments"]

# --- tokens demo ---
USERS = {
    "token_citizen_123": {"user_id": 42, "role": "citizen"},
    "token_staff_abc": {"user_id": 2, "role": "staff"},
    "token_admin_xyz": {"user_id": 3, "role": "admin"}
}

# cargar .env si lo usas
load_dotenv()

# Clave secreta para firmar JWT (defínela como variable de entorno en producción)
JWT_SECRET = os.getenv("JWT_SECRET", "cambiame_ahora_mismo")  # reemplaza en producción
JWT_ALG = "HS256"
JWT_EXP_HOURS = 8

users_col = db.get_collection("users")

def create_jwt_for_user(user_doc):
    payload = {
        "user_id": user_doc.get("user_id"),
        "role": user_doc.get("role"),
        "name": user_doc.get("name"),
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=JWT_EXP_HOURS)
    }
    token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALG)
    # jwt.encode devuelve bytes en pyjwt<2 y str en pyjwt>=2; forzamos str
    if isinstance(token, bytes):
        token = token.decode("utf-8")
    return token

def user_from_token(req):
    auth = req.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None

    # payload contiene user_id y role (según create_jwt_for_user)
    return {
        "user_id": payload.get("user_id"),
        "role": payload.get("role"),
        "name": payload.get("name")
    }

def oid_to_str(doc):
    if not isinstance(doc, dict):
        return doc
    return {k: (str(v) if isinstance(v, ObjectId) else v) for k,v in doc.items()}

# --- endpoints simples ---
@app.route("/health")
def health():
    return jsonify({"ok": True})

@app.route("/public/info")
def public_info():
    return jsonify({"ok": True, "message": "Información pública"})

@app.route("/requests", methods=["POST"])
def create_request():
    user = user_from_token(request)
    if not user or user.get("role") != "citizen":
        return jsonify({"ok": False, "error": "Unauthorized (citizen)"}), 403
    data = request.get_json(silent=True) or {}
    if not data.get("type") or not data.get("description"):
        return jsonify({"ok": False, "error": "type and description required"}), 400
    doc = {
        "citizen_id": user["user_id"],
        "type": data["type"],
        "description": data["description"],
        "created_at": datetime.datetime.utcnow()
    }
    res = requests_col.insert_one(doc)
    return jsonify({"ok": True, "id": str(res.inserted_id)})

@app.route("/payments", methods=["POST"])
def create_payment():
    user = user_from_token(request)
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 403
    data = request.get_json(silent=True) or {}
    if "amount" not in data or "method" not in data:
        return jsonify({"ok": False, "error": "amount and method required"}), 400
    doc = {
        "citizen_id": user.get("user_id"),
        "amount": float(data["amount"]),
        "method": data["method"],
        "created_at": datetime.datetime.utcnow()
    }
    res = payments_col.insert_one(doc)
    return jsonify({"ok": True, "transaction_id": str(res.inserted_id)})

@app.route("/citizen/record/<int:cid>", methods=["GET"])
def citizen_record(cid):
    user = user_from_token(request)
    if not user or user.get("role") not in ("staff","admin"):
        return jsonify({"ok": False, "error": "Unauthorized (staff/admin)"}), 403
    reqs = [oid_to_str(d) for d in requests_col.find({"citizen_id": cid})]
    pays = [oid_to_str(d) for d in payments_col.find({"citizen_id": cid})]
    return jsonify({"ok": True, "citizen_id": cid, "requests": reqs, "payments": pays})

# LISTAR SOLICITUDES - agregar a server.py
@app.route("/requests", methods=["GET"])
def list_requests():
    user = user_from_token(request)
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    # Si es staff/admin puede traer todas o filtrar por query ?citizen_id=42
    if user.get("role") in ("staff", "admin"):
        q = request.args.get("citizen_id")
        filt = {}
        if q:
            try:
                filt["citizen_id"] = int(q)
            except:
                return jsonify({"ok": False, "error": "citizen_id debe ser entero"}), 400
    else:
        # ciudadano: solo sus propias solicitudes
        filt = {"citizen_id": user.get("user_id")}

    docs = list(requests_col.find(filt).sort("created_at", -1))
    # convertir ObjectId a string
    for d in docs:
        d["_id"] = str(d["_id"])
    return jsonify({"ok": True, "count": len(docs), "requests": docs})
from bson.objectid import ObjectId

@app.route("/requests/<id>", methods=["DELETE"])
def delete_request(id):
    user = user_from_token(request)
    if not user:
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    # Buscar documento
    try:
        _id = ObjectId(id)
    except Exception:
        return jsonify({"ok": False, "error": "invalid id"}), 400

    doc = requests_col.find_one({"_id": _id})
    if not doc:
        return jsonify({"ok": False, "error": "not found"}), 404

    # permisos: ciudadano puede borrar SU propio request; staff/admin pueden borrar cualquiera
    if user.get("role") == "citizen":
        if doc.get("citizen_id") != user.get("user_id"):
            return jsonify({"ok": False, "error": "forbidden"}), 403

    # borrar
    requests_col.delete_one({"_id": _id})
    return jsonify({"ok": True})


# REGISTRO DE USUARIOS PÚBLICO
@app.route("/auth/register", methods=["POST"])
def register_public():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")

    if not name or not email or not password:
        return jsonify({"ok": False, "error": "Todos los campos son obligatorios"}), 400

    # Verificar si el email ya existe
    if users_col.find_one({"email": email}):
        return jsonify({"ok": False, "error": "Este correo ya está registrado"}), 400

    # Generar user_id incrementado
    last = users_col.find_one(sort=[("user_id", -1)])
    next_id = (last["user_id"] + 1) if last and last.get("user_id") else 1

    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())

    users_col.insert_one({
        "user_id": next_id,
        "name": name,
        "email": email,
        "password": hashed,
        "role": "citizen",  # todos los usuarios nuevos serán ciudadanos
        "created_at": datetime.datetime.utcnow()
    })

    return jsonify({"ok": True, "msg": "Registro exitoso"})


# ---------------------------
# Endpoint: login
# POST /auth/login
# body: { "email": "...", "password": "..." }
# respuesta: { ok: true, token: "...", role: "...", name: "..." }
# ---------------------------
@app.route("/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    password = data.get("password")
    if not email or not password:
        return jsonify({"ok": False, "error": "email and password required"}), 400

    user = users_col.find_one({"email": email})
    if not user:
        return jsonify({"ok": False, "error": "invalid credentials"}), 401

    hashed = user.get("password")
    # si por alguna razón el password se guardó como str, convertir a bytes
    if isinstance(hashed, str):
        hashed = hashed.encode("utf-8")

    if not bcrypt.checkpw(password.encode("utf-8"), hashed):
        return jsonify({"ok": False, "error": "invalid credentials"}), 401

    token = create_jwt_for_user(user)
    return jsonify({"ok": True, "token": token, "role": user.get("role"), "name": user.get("name")})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
