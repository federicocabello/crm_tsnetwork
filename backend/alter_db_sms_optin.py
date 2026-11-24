import os
from flask import Flask
from flask_mysqldb import MySQL
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.config["MYSQL_HOST"] = os.getenv("DB_HOST", "localhost")
app.config["MYSQL_USER"] = os.getenv("DB_USER", "root")
app.config["MYSQL_PASSWORD"] = os.getenv("DB_PASSWORD", "")
app.config["MYSQL_DB"] = os.getenv("DB_NAME", "administracion_tsnetwork")
app.config["MYSQL_PORT"] = int(os.getenv("DB_PORT", 3306))
app.config["MYSQL_CURSORCLASS"] = "DictCursor"

mysql = MySQL(app)

with app.app_context():
    cur = mysql.connection.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS clientes_sms_optin (
        id INT AUTO_INCREMENT PRIMARY KEY,
        cliente_id INT NULL,
        cita_id INT NULL,
        hoja_id INT NULL,
        tipo VARCHAR(50) NOT NULL,
        nombre VARCHAR(150) NOT NULL,
        telefono VARCHAR(30) NOT NULL,
        consent_service TINYINT(1) NOT NULL DEFAULT 1,
        consent_promo TINYINT(1) NOT NULL DEFAULT 0,
        consent_text TEXT NOT NULL,
        ip VARCHAR(50) NULL,
        user_agent VARCHAR(300) NULL,
        fecha DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        INDEX idx_cliente (cliente_id),
        INDEX idx_cita (cita_id),
        INDEX idx_telefono (telefono)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
    """)
    mysql.connection.commit()
    print("Tabla 'clientes_sms_optin' creada o verificada exitosamente.")
    cur.close()
