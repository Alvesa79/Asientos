#ESTA ES LA ULTIMA VERSION DEL SCRIPT DE ASIENTOS EN FUNCIONAMIENTO EN POLEN 2025-04-30
import json
import logging
import MySQLdb
import pyodbc
import time
import sys
from datetime import date
from decimal import Decimal

# Configurar logging
logging.basicConfig(
    filename='C:/Databoard/erp.log',
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)


def generar_asiento(numero):
    return f"CC{int(numero):08d}"


def obtener_fecha_actual():
    return date.today().strftime('%Y%m%d')


def insertar_diario(cursor, asiento, consecutivo, nit, cencos, cuenta, fuente, referencia, deb_local, deb_dol, cred_local, cred_dol, tasa, base_local, base_dol):
    sql = """
        INSERT INTO [POLEN].[POLEN].[DIARIO] (
            [ASIENTO],[CONSECUTIVO],[NIT],[CENTRO_COSTO],
            [CUENTA_CONTABLE],[FUENTE],[REFERENCIA],
            [DEBITO_LOCAL],[DEBITO_DOLAR],[CREDITO_LOCAL],[CREDITO_DOLAR],
            [DEBITO_UNIDADES],[CREDITO_UNIDADES],[TIPO_CAMBIO],
            [BASE_LOCAL],[BASE_DOLAR],
            [PROYECTO],[FASE],[DOCUMENTO_GLOBAL],
            [U_FLUJO_EFECTIVO],[U_PATRIMONIO_NETO],[U_MONEDA]
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?, '', '', '', '', '', '')
    """
    cursor.execute(sql, (
        asiento, consecutivo, nit, cencos, cuenta, fuente, referencia,
        deb_local, deb_dol, cred_local, cred_dol, tasa, base_local, base_dol
    ))


def ConsultaERP(df_conexion):
    logging.info("Iniciando conexión al ERP")
    driver = df_conexion['driver']
    server = df_conexion['servidor']
    database = df_conexion['BD']
    usuario = df_conexion['usuario']
    pwd = df_conexion['clave']
    ruta = df_conexion['ruta']
    try:
        con = pyodbc.connect(
            f"Driver={driver};Server={server};Database={database};uid={usuario};pwd={pwd}"
        )
        logging.info(f"Conexión SQL a {database} exitosa")
        print(f"Conexión SQL a {database} exitosa")
    except Exception as e:
        logging.error(f"Ocurrió un error al conectar a SQL Server: {e}")
        print(f"Ocurrió un error al conectar a SQL Server: {e}")
        return

    hoy = obtener_fecha_actual()

    try:
        with con.cursor() as cursor:
            cursor.execute("""
                SELECT dcc.TIPO,DOCUMENTO,MONTO,FECHA,TIPO_CAMBIO_DOLAR,
                    nit.NIT,APLICACION,IMPUESTO1,BASE_IMPUESTO1 
                FROM POLEN.DOCUMENTOS_CC dcc
				inner join polen.cliente cli on cli.CLIENTE=dcc.CLIENTE
				inner join polen.nit nit on nit.nit =cli.CONTRIBUYENTE
                WHERE (ASIENTO IS NULL OR ASIENTO='') AND dcc.TIPO IN ('FAC','N/C')
            """)
            documentos = cursor.fetchall()

            for doc in documentos:
                tipo, factura, monto, fecha, tasa, cliente, referencia, valiva, base = doc
                tasa = Decimal(str(tasa)) if tasa and Decimal(str(tasa)) > 0 else Decimal('1.0')
                montodol = round(Decimal(str(monto)) / tasa, 2)
                ivadol = round(Decimal(str(valiva)) / tasa, 2)
                basedol = round(Decimal(str(base)) / tasa, 2)
                fuente = 'FAC' + factura

                logging.info(f"Procesando documento {factura}")
                print(f"Procesando documento {factura}")

                # Obtener nuevo número de asiento
                cursor.execute("SELECT ULTIMO_ASIENTO FROM POLEN.PAQUETE WHERE PAQUETE='CC'")
                last_asiento = cursor.fetchone()[0]
                numero_asiento = int(last_asiento.replace('CC', '')) + 1
                asiento = generar_asiento(numero_asiento)

                # Insertar encabezado de asiento
                cursor.execute("""
                    INSERT INTO [POLEN].[POLEN].[ASIENTO_DE_DIARIO] (
                        ASIENTO,PAQUETE,TIPO_ASIENTO,FECHA,CONTABILIDAD,ORIGEN,CLASE_ASIENTO,
                        TOTAL_DEBITO_LOC,TOTAL_DEBITO_DOL,TOTAL_CREDITO_LOC,TOTAL_CREDITO_DOL,
                        ULTIMO_USUARIO,FECHA_ULT_MODIF,MARCADO,NOTAS,TOTAL_CONTROL_LOC,
                        TOTAL_CONTROL_DOL,USUARIO_CREACION,FECHA_CREACION,DEPENDENCIA,DOCUMENTO_GLOBAL
                    ) VALUES (?, 'CC', 'CC', ?, 'A', 'CC', 'N',
                            ?, ?, ?, ?,
                            'SA', ?, 'N', 'Documento introducido desde Cuentas por Cobrar', ?, ?,
                            'SA', ?, '', '')
                """, (asiento, fecha, monto, montodol, monto, montodol, hoy, monto, montodol, hoy))

                con.commit()

                if tipo == 'FAC':
                    insertar_diario(cursor, asiento, 1, cliente, '00.00.00.00.00', '13.1.1.1.2.05', fuente, referencia,
                                    monto, montodol, 0, 0, tasa, 0, 0)
                    insertar_diario(cursor, asiento, 2, cliente, '00.00.00.00.00', '24.1.8.1.1.05', fuente, referencia,
                                    0, 0, valiva, ivadol, tasa, base, basedol)
                else:  # N/C
                    insertar_diario(cursor, asiento, 1, cliente, '00.00.00.00.00', '13.1.1.1.2.05', fuente, referencia,
                                    0, 0, monto, montodol, tasa, 0, 0)
                    insertar_diario(cursor, asiento, 2, cliente, '00.00.00.00.00', '24.1.8.1.1.05', fuente, referencia,
                                    valiva, ivadol, 0, 0, tasa, base, basedol)

                cursor.execute("UPDATE POLEN.PAQUETE SET ULTIMO_ASIENTO=? WHERE PAQUETE='CC'", (asiento,))
                cursor.execute("UPDATE POLEN.DOCUMENTOS_CC SET ASIENTO=?, ASIENTO_PENDIENTE='N' WHERE DOCUMENTO=?", (asiento, factura))
                con.commit()

                # Procesar ítems de la factura
                cursor.execute("""
                    SELECT DCC.TIPO, DET.FACTURA, DET.CODPRODUCTO,
                        CASE WHEN DCC.TIPO='FAC' THEN DET.VRUNITARIO ELSE 0 END AS VALORCRE,
                        CASE WHEN DCC.TIPO!='FAC' THEN DET.VRUNITARIO ELSE 0 END AS VALORDEB,
                        COD.CUENTA_CONTABLE, DCC.ASIENTO, CENTRO_COSTO
                    FROM POLEN.DETFACTURA DET
                    JOIN POLEN.DOCUMENTOS_CC DCC ON DCC.DOCUMENTO = DET.FACTURA
                    JOIN POLEN.CODIGO_CTAPOLEN COD ON COD.CODIGO = DET.CODPRODUCTO
                    WHERE DCC.DOCUMENTO = ?
                """, (factura,))
                items = cursor.fetchall()

                for item in items:
                    _, _, producto, valorcred, valordeb, cuenta, _, cencos = item
                    cuenta = cuenta[:13]
                    #print(f"Procesando {factura}-{producto}")
                    
                    cursor.execute("SELECT MAX(CONSECUTIVO) FROM POLEN.DIARIO WHERE ASIENTO=?", (asiento,))
                    max_linea = cursor.fetchone()[0]
                    numlinea = 1 if max_linea is None else max_linea + 1

                    valordebdol = round(Decimal(str(valordeb)) / tasa, 2)
                    valorcredol = round(Decimal(str(valorcred)) / tasa, 2)

                    insertar_diario(cursor, asiento, numlinea, cliente, cencos, cuenta, fuente, referencia,
                                    valordeb, valordebdol, valorcred, valorcredol, tasa, 0, 0)

                cursor.execute("UPDATE POLEN.DOCUMENTOS_CC SET APROBADO='S' WHERE DOCUMENTO=?", (factura,))
                con.commit()

            logging.info("Documentos procesados exitosamente")
            print("Documentos procesados exitosamente")
    except Exception as e:
        logging.error(f"Error durante la ejecución de la consulta ERP: {e}")
        print(f"Error durante la ejecución de la consulta ERP: {e}")
    finally:
        con.close()
        logging.info("Conexión cerrada")
        print("Conexión cerrada")
    time.sleep(5)

df_conexion = {}

try:
    logging.info("Abriendo Archivo de Configuración")
    print("Abriendo Archivo de Configuración")
    with open('C:/ConfigFE/configDS.json', "r") as f:
        content = f.read()
    jsondecoded = json.loads(content)
    df_conexion['nit'] = jsondecoded["NIT"]
except Exception as e:
    logging.error(f"Error leyendo archivo de configuración: {e}")
    print("Error leyendo archivo de configuración")
    raise

try:
    logging.info("Conectando con AWS")
    print("Conectando con AWS")
    miConexion = MySQLdb.connect(
        host='pronosneco.cog7zhynxhqk.us-east-1.rds.amazonaws.com',
        user='admin',
        passwd='Sanchez8779',
        db='Databoard'
    )
    cur = miConexion.cursor()
    df_conexion['miConexion'] = miConexion
    df_conexion['cur'] = cur
except Exception as e:
    logging.error(f"Error al conectar con la base de datos: {e}")
    print("Error al conectar con la base de datos")
    raise

try:
    cur.execute("SELECT * FROM Databoard.Clientes WHERE nit = (%s);", [df_conexion['nit']])
    rows = cur.fetchall()

    if len(rows) > 0:
        df_config = rows
        cur.execute("SELECT * FROM Databoard.URL;")
        rows = cur.fetchall()
        if rows is not None:
            df_api = rows

        logging.info("Validando que el cliente esté activo")
        print("Validando que el cliente esté activo")
        if df_config[0][2] == 1:
            logging.info("Usuario activo")
            df_conexion['activo'] = '1'
            
            df_conexion.update({
                'ruta': df_config[0][4],
                'servidor': df_config[0][5],
                'usuario': df_config[0][6],
                'clave': df_config[0][7],
                'BD': df_config[0][8],
                'empresa': df_config[0][9],
                'driver': df_config[0][25],
            })
            ConsultaERP(df_conexion)
            try:
                ConsultaERP(df_conexion)
            except Exception as e:
                logging.error(f"Error al ejecutar ConsultaERP: {e}")
                print("Error al ejecutar ConsultaERP")
        else:
            logging.warning(f"Cliente {df_conexion['nit']} inactivo. Comuníquese con DataboardCol.")
            print(f"Cliente {df_conexion['nit']} inactivo. Comuníquese con DataboardCol.")
    else:
        logging.warning(f"Cliente {df_conexion['nit']} no existe.")
        print(f"Cliente {df_conexion['nit']} no existe.")
except Exception as e:
    logging.error(f"Error en la validación o carga de datos: {e}")
    print("Error en la validación o carga de datos")
    raise


