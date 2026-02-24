
import logging
import sys

def configurar_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler("Asientos.log", encoding="utf-8"),
            logging.StreamHandler(sys.stdout)
        ]
    )
