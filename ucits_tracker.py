"""UCITS Tracker v3.1

Indicadores y trazabilidad para ETF/ETC y Bitcoin.
- Verifica identidad del instrumento contra la página oficial del emisor.
- Verifica el símbolo/moneda/mercado reportados por Yahoo Finance.
- Para BTC contrasta además la cotización con Coinbase Exchange.
- No calcula ni almacena ponderaciones de cartera.

Dependencias: pandas, numpy, requests
Instalación: pip install pandas numpy requests
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any

import numpy as np
import pandas as pd
import requests

# -----------------------------------------------------------------------------
# CONFIGURACIÓN
# -----------------------------------------------------------------------------
BLOQUE_INVERSION_USD = 1500.0
TZ_LOCAL = ZoneInfo("America/Montevideo")
HISTORIAL_YAHOO = "5y"
MAX_REINTENTOS = 3
ESPERA_REINTENTO_SEG = 2
TIMEOUT_HTTP = 20

# Cartilla Gletir Global Autogestión vigente desde 22/01/2026.
# Europa: 0,75%, mínimo USD 12; USA: 0,75%, mínimo USD 10.
# Para precio < USD 5: USD 0,05 por acción, sujeto al mínimo indicado.
