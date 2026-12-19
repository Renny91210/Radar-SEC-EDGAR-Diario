import time
import requests
import pandas as pd
import xml.etree.ElementTree as ET

# 1. Identificación obligatoria ante la SEC (pon tu correo real)
HEADERS = {
    "User-Agent": "RadarInstitucional/1.0 (rennymercato@gmail.com)",
    "Accept-Encoding": "gzip, deflate",
}

# 2. Fondos institucionales a monitorear por CIK
FONDOS_CIKS = {
    "Berkshire Hathaway (Buffett)": "0001067983",
    "Pershing Square (Ackman)": "0001336528",
    "Appaloosa (Tepper)": "0001656456",
    "Duquesne Family Office (Druckenmiller)": "0001536411",
    "Scion Asset Management (Burry)": "0001649339",
}

# 3. Acciones puntuales a monitorear por Ticker (captura compras de CEOs/directivos < 1%)
TICKERS_SEGUIMIENTO = ["OXY", "GOOGL", "MSFT", "BRK-B", "NU"]


def obtener_mapa_tickers() -> dict:
    """Descarga el diccionario oficial Ticker -> CIK (10 dígitos) de la SEC."""
    time.sleep(0.15)
    url = "https://www.sec.gov/files/company_tickers.json"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    return {
        item["ticker"].upper(): str(item["cik_str"]).zfill(10)
        for item in resp.json().values()
    }


def obtener_envios_alta_frecuencia(etiqueta: str, cik_10: str) -> pd.DataFrame:
    """Consulta Form 4 (2 días) y Schedule 13D/13G (2 a 5 días) de un CIK."""
    time.sleep(0.15)
    url = f"https://data.sec.gov/submissions/CIK{cik_10}.json"
    resp = requests.get(url, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    recent = resp.json()["filings"]["recent"]

    formularios_objetivo = ("4", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A")
    registros = []

    for i, form in enumerate(recent["form"]):
        if form in formularios_objetivo:
            acc_num = recent["accessionNumber"][i]
            primary_doc = recent["primaryDocument"][i]
            raw_doc = primary_doc.split("/")[-1] if "/" in primary_doc else primary_doc
            cik_sin_ceros = str(int(cik_10))
            acc_sin_guiones = acc_num.replace("-", "")

            registros.append({
                "origen_monitoreo": etiqueta,
                "formulario": form,
                "fecha_presentacion": recent["filingDate"][i],
                "fecha_reporte": recent["reportDate"][i],
                "accession_number": acc_num,
                "raw_url": f"https://www.sec.gov/Archives/edgar/data/{cik_sin_ceros}/{acc_sin_guiones}/{raw_doc}",
                "link_sec": f"https://www.sec.gov/Archives/edgar/data/{cik_sin_ceros}/{acc_sin_guiones}/{primary_doc}",
            })
    return pd.DataFrame(registros)


def parsear_form4_xml(etiqueta: str, xml_url: str, link_sec: str) -> list[dict]:
    """Extrae compras y ventas exactas desde el XML del Form 4."""
    time.sleep(0.15)
    resp = requests.get(xml_url, headers=HEADERS, timeout=20)
    resp.raise_for_status()

    root = ET.fromstring(resp.content)
    ticker = root.findtext(".//issuer/issuerTradingSymbol", default="N/A")
    empresa = root.findtext(".//issuer/issuerName", default="N/A")
    comprador_vendedor = root.findtext(".//reportingOwner/reportingOwnerId/rptOwnerName", default="N/A")
    cargo = root.findtext(".//reportingOwner/reportingOwnerRelationship/officerTitle", default="")

    operaciones = []
    for tx in root.findall(".//nonDerivativeTable/nonDerivativeTransaction"):
        fecha = tx.findtext(".//transactionDate/value", default="")
        codigo = tx.findtext(".//transactionCoding/transactionCode", default="")
        acciones = float(tx.findtext(".//transactionAmounts/transactionShares/value", default="0") or 0)
        precio = float(tx.findtext(".//transactionAmounts/transactionPricePerShare/value", default="0") or 0)
        adq_disp = tx.findtext(".//transactionAmounts/transactionAcquiredDisposedCode/value", default="")
        tenencia_final = float(tx.findtext(".//postTransactionAmounts/sharesOwnedFollowingTransaction/value", default="0") or 0)

        operaciones.append({
            "origen_monitoreo": etiqueta,
            "ticker": ticker,
            "empresa": empresa,
            "reportante": comprador_vendedor,
            "cargo": cargo if cargo else "Accionista >10% / Director",
            "fecha_operacion": fecha,
            "codigo_tx": codigo,  # P = Compra mercado abierto | S = Venta mercado abierto
            "direccion": "COMPRA" if adq_disp == "A" else "VENTA",
            "acciones": acciones,
            "precio_usd": precio,
            "monto_usd": round(acciones * precio, 2),
            "acciones_totales_tras_tx": tenencia_final,
            "link_oficial_sec": link_sec,
        })
    return operaciones


if __name__ == "__main__":
    print("1. Descargando mapa de tickers de la SEC...")
    mapa_tickers = obtener_mapa_tickers()

    objetivos = dict(FONDOS_CIKS)
    for t in TICKERS_SEGUIMIENTO:
        t_clean = t.upper().replace(".", "-")
        if t_clean in mapa_tickers:
            objetivos[f"Ticker: {t_clean}"] = mapa_tickers[t_clean]

    print(f"2. Consultando {len(objetivos)} entidades monitoreadas...\n")
    todos_envios = []
    for etiqueta, cik in objetivos.items():
        print(f"   -> {etiqueta} (CIK {cik})")
        df_f = obtener_envios_alta_frecuencia(etiqueta, cik)
        if not df_f.empty:
            todos_envios.append(df_f)

    if not todos_envios:
        print("No se encontraron reportes.")
        exit()

    df_general = pd.concat(todos_envios, ignore_index=True)
    df_general = df_general.drop_duplicates(subset=["accession_number"]).sort_values("fecha_presentacion", ascending=False)
    df_general.drop(columns=["raw_url"]).to_csv("alertas_sec_13dg_form4.csv", index=False, encoding="utf-8-sig")

    # Procesar los 25 Form 4 más recientes
    df_form4 = df_general[df_general["formulario"] == "4"].head(25)
    detalle_tx = []
    for _, fila in df_form4.iterrows():
        try:
            detalle_tx.extend(parsear_form4_xml(fila["origen_monitoreo"], fila["raw_url"], fila["link_sec"]))
        except Exception as e:
            print(f"   [Aviso] No se pudo leer XML {fila['accession_number']}: {e}")

    df_detalle = pd.DataFrame(detalle_tx)
    if not df_detalle.empty:
        df_detalle.to_csv("detalle_compras_ventas_form4.csv", index=False, encoding="utf-8-sig")

        # Filtrar compras puras en mercado abierto (código P)
        compras_reales = df_detalle[df_detalle["codigo_tx"] == "P"]
        print("\n=== COMPRAS EN MERCADO ABIERTO DETECTADAS (CÓDIGO P) ===")
        if not compras_reales.empty:
            print(compras_reales[["ticker", "reportante", "cargo", "fecha_operacion", "acciones", "precio_usd", "monto_usd"]].to_string(index=False))
        else:
            print("Sin compras código P en los últimos 25 Form 4 revisados (revisa detalle_compras_ventas_form4.csv para ver ventas o adjudicaciones).")

    print("\n=== ÚLTIMOS REPORTES >5% (SCHEDULE 13D / 13G) ===")
    df_13 = df_general[df_general["formulario"].str.contains("13")].head(10)
    print(df_13[["origen_monitoreo", "formulario", "fecha_presentacion", "link_sec"]].to_string(index=False))