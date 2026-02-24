from logging_conf import configurar_logging
from db import connect_to_aws, connect_to_erp
from app import AsientoApp
import logging

def main():
    configurar_logging()
    try:
        cfg_email, cfg = connect_to_aws()
        conn = connect_to_erp(cfg)
        
        # Usa el motor de la aplicación
        app = AsientoApp(conn)
        success = app.insert_asiento()
        
        if success:
            logging.info("Ajustando diferencias...")
            app.ajustar()
            logging.info("Proceso de generación de asientos finalizado.")
        else:
            logging.error("El proceso finalizó con algunos errores.")
            
    except Exception as e:
        logging.error(f"Error fatal en el proceso: {e}")

if __name__ == "__main__":
    main()


