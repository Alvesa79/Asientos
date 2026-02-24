
from ntpath import join
from logging_conf import configurar_logging
import logging
from datetime import datetime
from decimal import Decimal


class AsientoApp:
    def __init__(self, conn):
        self.conn = conn

    def insert_asiento(self) -> bool:
        try:
            with self.conn.cursor() as cursor:
                logging.info("Consultando documentos nuevos...")
                cursor.execute(
                    """SELECT dcc.TIPO, DOCUMENTO, MONTO, FECHA, TIPO_CAMBIO_DOLAR,
                    nit.NIT, APLICACION, IMPUESTO1, BASE_IMPUESTO1 
                    FROM POLEN.DOCUMENTOS_CC dcc
                    INNER JOIN POLEN.CLIENTE cli ON cli.CLIENTE = dcc.CLIENTE
                    INNER JOIN POLEN.NIT nit ON nit.NIT = cli.CONTRIBUYENTE
                    WHERE (ASIENTO IS NULL OR ASIENTO = '') AND dcc.TIPO IN ('FAC', 'N/C')"""
                )
                df_procesar = cursor.fetchall()
                
                if not df_procesar:
                    logging.info("No hay documentos nuevos para procesar.")
                    return True

                hoy = datetime.now().strftime('%Y%m%d')
                for registro in df_procesar:
                    tipo, factura, monto, fecha, tasa, nit_id, referencia, valiva, base = registro
                    tasa = Decimal(str(tasa)) if tasa and Decimal(str(tasa)) > 0 else Decimal('1.0')
                    montodol = round(Decimal(str(monto)) / tasa, 2)
                    
                    logging.info(f"Procesando documento: {factura}")

                    try:
                        # 1. Obtener nuevo número de asiento
                        cursor.execute("SELECT ULTIMO_ASIENTO FROM POLEN.PAQUETE WHERE PAQUETE='CC'")
                        last_asiento = cursor.fetchone()[0]
                        numero_asiento = int(last_asiento.replace('CC', '')) + 1
                        asiento = f"CC{str(numero_asiento).zfill(len(last_asiento)-2)}"

                        # 2. Insertar encabezado de asiento
                        cursor.execute("""
                            INSERT INTO [POLEN].[POLEN].[ASIENTO_DE_DIARIO] (
                                ASIENTO, PAQUETE, TIPO_ASIENTO, FECHA, CONTABILIDAD, ORIGEN, CLASE_ASIENTO,
                                TOTAL_DEBITO_LOC, TOTAL_DEBITO_DOL, TOTAL_CREDITO_LOC, TOTAL_CREDITO_DOL,
                                ULTIMO_USUARIO, FECHA_ULT_MODIF, MARCADO, NOTAS, TOTAL_CONTROL_LOC,
                                TOTAL_CONTROL_DOL, USUARIO_CREACION, FECHA_CREACION, DEPENDENCIA, DOCUMENTO_GLOBAL
                            ) VALUES (?, 'CC', 'CC', ?, 'A', 'CC', 'N', ?, ?, ?, ?, 'SA', ?, 'N', 
                                     'Documento introducido desde Cuentas por Cobrar', ?, ?, 'SA', ?, '', '')
                        """, (asiento, fecha, monto, montodol, monto, montodol, hoy, monto, montodol, hoy))

                        # 3. Insertar líneas básicas en el DIARIO
                        fuente = f"{tipo}{factura}"
                        # Línea 1: Cuentas por Cobrar
                        hecho = self.insert_diario(
                            cursor, asiento, 1, nit_id, '00.00.00.00.00', '13.1.1.1.2.05', fuente, referencia,
                            monto if tipo == 'FAC' else 0, montodol if tipo == 'FAC' else 0,
                            monto if tipo != 'FAC' else 0, montodol if tipo != 'FAC' else 0,
                            tasa, 0, 0
                        )
                        if not hecho: raise Exception("Error al insertar línea 1 de diario")

                        # Línea 2: IVA
                        ivadol = round(Decimal(str(valiva)) / tasa, 2)
                        basedol = round(Decimal(str(base)) / tasa, 2)
                        hecho = self.insert_diario(
                            cursor, asiento, 2, nit_id, '00.00.00.00.00', '24.1.8.1.1.05', fuente, referencia,
                            valiva if tipo != 'FAC' else 0, ivadol if tipo != 'FAC' else 0,
                            valiva if tipo == 'FAC' else 0, ivadol if tipo == 'FAC' else 0,
                            tasa, base, basedol
                        )
                        if not hecho: raise Exception("Error al insertar línea 2 de diario")

                        # 4. Procesar ítems de la factura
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
                            
                            cursor.execute("SELECT MAX(CONSECUTIVO) FROM POLEN.DIARIO WHERE ASIENTO=?", (asiento,))
                            max_linea = cursor.fetchone()[0]
                            numlinea = 1 if max_linea is None else max_linea + 1

                            valordebdol = round(Decimal(str(valordeb)) / tasa, 2)
                            valorcredol = round(Decimal(str(valorcred)) / tasa, 2)

                            hecho = self.insert_diario(cursor, asiento, numlinea, nit_id, cencos, cuenta, fuente, referencia,
                                            valordeb, valordebdol, valorcred, valorcredol, tasa, 0, 0)
                            if not hecho: raise Exception(f"Error al insertar ítem {producto}")

                        # 5. Actualizar documentos y paquete
                        cursor.execute("UPDATE POLEN.PAQUETE SET ULTIMO_ASIENTO = ? WHERE PAQUETE = 'CC'", (asiento,))
                        cursor.execute("UPDATE POLEN.DOCUMENTOS_CC SET ASIENTO = ? WHERE DOCUMENTO = ? AND TIPO = ?", (asiento, factura, tipo))
                        
                        self.conn.commit()
                        logging.info(f"Asiento {asiento} insertado correctamente para documento {factura}.")

                    except Exception as e:
                        self.conn.rollback()
                        logging.error(f"Error procesando documento {factura}: {e}")
                        continue

                return True
        except Exception as e:
            logging.error(f"Error general en insert_asiento: {e}")
            return False

    def insert_diario(self, cursor, asiento, consecutivo, nit, cencos, cuenta, fuente, referencia, deb_local, deb_dol, cred_local, cred_dol, tasa, base_local, base_dol) -> bool:  
        try:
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
            return True
        except Exception as e:
            logging.error(f"Error al insertar en DIARIO: {e}")
            return False
    
    def ajustar(self) -> bool:
        """
        Ejecuta el cursor SQL para ajustar las diferencias en el diario.
        """
        try:
            with self.conn.cursor() as cursor:
                sql = """
                --DECLARAMOS LAS VARIABLES PARA EL CURSOR
                DECLARE
                    @ASIENTO AS VARCHAR(25),
                    @DIFERENCIA AS DECIMAL(15,2),
                    @DEBITO AS DECIMAL(15,2),
                    @FUENTE AS VARCHAR(25)

                --DECLARAMOS EL CURSOR E INDICAMOS EL ORIGEN DE LOS DATOS 
                DECLARE CursorAjuste Cursor Scroll
                FOR SELECT 
                    ASIENTO, 
                    SUM(DEBITO_DOLAR) - SUM(CREDITO_DOLAR) as DIFERENCIA,
                    SUM(DEBITO_DOLAR) AS DEBITO,
                    FUENTE
                FROM POLEN.DIARIO
                GROUP BY ASIENTO, FUENTE
                HAVING SUM(DEBITO_DOLAR) - SUM(CREDITO_DOLAR) <> 0 AND ASIENTO LIKE 'CC%'

                --ALMACENAMOS LOS DATOS DEL CURSOR EN VARIABLES
                OPEN CursorAjuste
                FETCH NEXT FROM CursorAjuste INTO @ASIENTO, @DIFERENCIA, @DEBITO, @FUENTE

                WHILE (@@FETCH_STATUS=0)
                    BEGIN
                        IF @DIFERENCIA  <> 0 AND @FUENTE LIKE 'FAC%'
                            BEGIN
                                UPDATE POLEN.DIARIO SET CREDITO_DOLAR = CREDITO_DOLAR + @DIFERENCIA WHERE CUENTA_CONTABLE LIKE '4%' AND ASIENTO=@ASIENTO
                                UPDATE POLEN.ASIENTO_DE_DIARIO SET TOTAL_DEBITO_DOL=@DEBITO, TOTAL_CREDITO_DOL=@DEBITO WHERE ASIENTO=@ASIENTO
                            END
                        FETCH NEXT FROM CursorAjuste INTO @ASIENTO, @DIFERENCIA, @DEBITO, @FUENTE
                    END

                CLOSE CursorAjuste
                DEALLOCATE CursorAjuste
                """
                cursor.execute(sql)
                self.conn.commit()
                logging.info("Ajuste de diferencias finalizado correctamente.")
                return True
        except Exception as e:
            logging.error(f"Error al ejecutar el ajuste: {e}")
            return False
