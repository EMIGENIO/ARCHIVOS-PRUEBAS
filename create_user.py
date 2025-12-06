import os
import bcrypt
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.server_api import ServerApi

# cargar .env
load_dotenv()

uri = os.getenv("MONGO_URI")
client = MongoClient(uri, server_api=ServerApi('1'))
db = client.get_database("municipal_db")
users_col = db.get_collection("users")

def create_user(email, password, role, name):
    # generar user_id incremental
    last = users_col.find_one(sort=[("user_id", -1)])
    next_id = (last["user_id"] + 1) if last and last.get("user_id") else 1

    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())

    users_col.insert_one({
        "email": email,
        "password": hashed,
        "role": role,
        "name": name,
        "user_id": next_id
    })

    print(f"Usuario creado: {email} (rol: {role}, id: {next_id})")

# Crear los dos usuarios demo
create_user("usuario@ejemplo.com", "123456", "citizen", "Juan Pérez")
create_user("admin@ejemplo.com", "admin123", "staff", "Administrador Municipal")
