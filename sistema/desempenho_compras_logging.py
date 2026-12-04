"""Bounded local performance logs. File failures never interrupt a purchase."""
from logging.handlers import RotatingFileHandler
from pathlib import Path
import logging
import time


class FormatoDesempenhoCompra(logging.Formatter):
    converter = time.gmtime


class ArquivoDesempenhoCompra(RotatingFileHandler):
    def _open(self):
        Path(self.baseFilename).parent.mkdir(parents=True, exist_ok=True)
        return super()._open()

    def handleError(self, record):
        # A read-only/full disk must not affect financial/stock transactions.
        # The separate console handler still receives the safe metrics record.
        pass
