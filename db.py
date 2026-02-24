
import pyodbc
import MySQLdb
import json
import logging
import sys

CONFIG_FILE_PATH = 'C:/ConfigFE/configDS.json'
cfg_email = None


def connect_to_aws():
    global cfg_email
    #Lee el archivo configDS.json
    with open(CONFIG_FILE_PATH, "r") as f:
        cfg_email = json.load(f)

    try:
        #Conecta a la base de datos MySQL
        con = MySQLdb.connect(
            host="pronosneco.cog7zhynxhqk.us-east-1.rds.amazonaws.com",
            user="admin",
            passwd="Sanchez8779",
            db="Databoard"
        )
        cur = con.cursor()
        logging.info("Conectado a la base de datos MySQL")
    except Exception as e:
        logging.error(f"Error al conectar a la base de datos: {e}")
        enviar_error("Error al conectar a la base de datos MySQL", str(e))
        sys.exit(1)
    
    #Consulta la base de datos de clientes
    cur.execute("SELECT * FROM Databoard.Clientes WHERE nit=%s", [cfg_email["NIT"]])
    data = cur.fetchone()

    #Consulta la base de datos de URL
    mode = data[3]
    cur.execute("SELECT * FROM Databoard.URL WHERE modo=%s", [mode])
    data_api = cur.fetchone()

    if data[2] == 1:
        logging.info(data[1] + " se encuentra Activo")
    else:
        logging.info(data[1] + " se encuentra Inactivo")
        sys.exit(1)
    
    urlrangos = ""
    urlApi = ""
    if data_api:
        urlrangos = data_api[1]
        urlApi = data_api[2]

    return cfg_email, {
        "server": data[5],
        "user_sql": data[6],
        "password_sql": data[7],
        "DB": data[8],
        "path": data[4],
        "user": data[10],
        "password": data[11],
        "urlApi": urlApi,
        "urlrangos": urlrangos,
        'Razon_Social': data[1],
        'compania' : data[9],
        'agrupar': data[24]
    }

def connect_to_erp(cfg):
    #Conecta a la base de datos SQL Server
    try:
        conn_str = (
            f"Driver={{SQL Server}};"
            f"Server={cfg['server']};"
            f"Database={cfg['DB']};"
            f"UID={cfg['user_sql']};"
            f"PWD={cfg['password_sql']};"
        )
        logging.info("Conectado a la base de datos SQL Server " + cfg['DB'])
        return pyodbc.connect(conn_str)
    except Exception as e:
        logging.error(f"Error al conectar a la base de datos: {e}")
        enviar_error("Error al conectar a la base de datos ERP", str(e))
        sys.exit(1)

