import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd
import yfinance as yf

# Catálogo maestro identificado por ISIN (fuente: fichas oficiales iShares / Invesco)
INSTRUMENTOS_MASTER = [
    {
        "isin": "IE00B5BMR087",
        "ticker": "CSPX.L",
        "bolsa": "LSE",
        "nombre": "iShares Core S&P 500 UCITS ETF",
        "tipo_instrumento": "ETF",
        "clase_activo": "Renta Variable EE.UU.",
        "es_ucits": True,
        "gestora": "BlackRock",
        "domicilio": "Irlanda",
        "subyacente": "S&P 500",
        "politica": "Acumulación",
        "respaldo": "Réplica física",
        "ter": "0.07%",
        "moneda_cotizacion": "USD",
        "moneda_base": "USD",
        "estado": "Activo",
    },
    {
        "isin": "IE00B4L5Y983",
        "ticker": "IWDA.L",
        "bolsa": "LSE",
        "nombre": "iShares Core MSCI World UCITS ETF",
        "tipo_instrumento": "ETF",
        "clase_activo": "Renta Variable Global Desarrollada",
        "es_ucits": True,
        "gestora": "BlackRock",
        "domicilio": "Irlanda",
        "subyacente": "MSCI World",
        "politica": "Acumulación",
        "respaldo": "Réplica física",
        "ter": "0.20%",
        "moneda_cotizacion": "USD",
        "moneda_base": "USD",
        "estado": "Activo",
    },
    {
        "isin": "IE00BKM4GZ66",
        "ticker": "EIMI.L",
        "bolsa": "LSE",
        "nombre": "iShares Core MSCI EM IMI UCITS ETF",
        "tipo_instrumento": "ETF",
        "clase_activo": "Renta Variable Mercados Emergentes",
        "es_ucits": True,
        "gestora": "BlackRock",
        "domicilio": "Irlanda",
        "subyacente": "MSCI EM IMI",
        "politica": "Acumulación",
        "respaldo": "Réplica física",
        "ter": "0.18%",
        "moneda_cotizacion": "USD",
        "moneda_base": "USD",
        "estado": "Watchlist",
    },
    {
        "isin": "IE00B579F325",
        "ticker": "SGLD.L",
        "bolsa": "LSE",
        "nombre": "Invesco Physical Gold ETC",
        "tipo_instrumento": "ETC",
        "clase_activo": "Commodities / Oro",
        "es_ucits": False,
        "gestora": "Invesco",
        "domicilio": "Irlanda",
        "subyacente": "LBMA Gold Price",
        "politica": "Sin distribución de dividendos",
        "respaldo": "Oro físico asignado",
        "ter": "0.12%",
        "moneda_cotizacion": "USD",
        "moneda_base": "USD",
        "estado": "Watchlist",
    },
]


def calcular_rsi_wilder(series: pd.Series, period: int = 14) -> float:
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    last_gain = float(gain.iloc[-1])
    last_loss = float(loss.iloc[-1])

    if last_gain == 0 and last_loss == 0:
        return 50.0
    if last_loss == 0:
        return 100.0

    rs = last_gain / last_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return round(rsi, 2)


def clasificar_tendencia(precio: float, sma_50: float, sma_200: float) -> str:
    if precio > sma_50 and sma_50 > sma_200:
        return "Alcista (Precio > SMA50 > SMA200)"
    if precio > sma_200 and precio <= sma_50:
        return "Corrección en tendencia alcista (SMA200 < Precio <= SMA50)"
    if precio > sma_200 and sma_50 <= sma_200:
        return "Recuperación temprana (Precio > SMA200 >= SMA50)"
    return "Bajista (Precio <= SMA200)"


def contar_dias_habiles_desfase(fecha_cotiz_lse, ahora_lse) -> int:
    # Cuenta días hábiles (lun-vie) entre la última rueda registrada y hoy en hora de Londres
    dias_habiles = np.busday_count(
        fecha_cotiz_lse.date().isoformat(),
        ahora_lse.date().isoformat(),
    )
    return int(max(0, dias_habiles))


def main():
    tz_lse = ZoneInfo("Europe/London")
    ahora_utc = datetime.now(timezone.utc)
    ahora_lse = ahora_utc.astimezone(tz_lse)
    hoy_str = ahora_utc.strftime("%Y-%m-%d")

    filas = []
    resumen_md = [
        f"# REPORTE CUANTITATIVO DE INSTRUMENTOS COTIZADOS (LSE) — {hoy_str}",
        "Fuente de precios: Yahoo Finance (LSE) | Ficha estructural: Emisores oficiales (iShares / Invesco).\n",
    ]

    for inst in INSTRUMENTOS_MASTER:
        isin = inst["isin"]
        ticker = inst["ticker"]
        moneda = inst["moneda_cotizacion"]

        try:
            df = yf.Ticker(ticker).history(period="1y", auto_adjust=True)
            if df.empty or len(df) < 200:
                raise ValueError(f"Historial insuficiente ({len(df)} ruedas disponibles; mínimo 200)")

            close = df["Close"].dropna()
            precio = round(float(close.iloc[-1]), 2)

            # Normalización horaria a Londres (LSE) y cálculo de desfase en días hábiles
            ts_ultimo = close.index[-1]
            if ts_ultimo.tzinfo is None:
                ts_ultimo_lse = ts_ultimo.tz_localize(tz_lse)
            else:
                ts_ultimo_lse = ts_ultimo.tz_convert(tz_lse)

            fecha_ultima_cotiz = ts_ultimo_lse.strftime("%Y-%m-%d")
            dias_habiles_desfase = contar_dias_habiles_desfase(ts_ultimo_lse, ahora_lse)

            if dias_habiles_desfase <= 2:
                estado_dato = "OK"
                validacion = f"OK (desfase {dias_habiles_desfase}d hábiles)"
            else:
                estado_dato = "DESACTUALIZADO"
                validacion = f"ALERTA: {dias_habiles_desfase} días hábiles sin cierre nuevo"

            # Indicadores cuantitativos basados en sesiones bursátiles reales
            var_5_ses = round(((precio / float(close.iloc[-6])) - 1) * 100, 2)
            var_21_ses = round(((precio / float(close.iloc[-22])) - 1) * 100, 2)
            sma_50 = round(float(close.rolling(50).mean().iloc[-1]), 2)
            sma_200 = round(float(close.rolling(200).mean().iloc[-1]), 2)
            dist_sma200 = round(((precio / sma_200) - 1) * 100, 2)
            rsi_14 = calcular_rsi_wilder(close, 14)

            retornos = close.pct_change().dropna()
            vol_hist_90_ses = round(float(retornos.tail(90).std() * np.sqrt(252) * 100), 2)
            max_dd_1y = round(float(((close / close.cummax()) - 1.0).min() * 100), 2)

            tendencia = clasificar_tendencia(precio, sma_50, sma_200)

            filas.append({
                "Fecha_Ejecucion": hoy_str,
                "Fecha_Ultima_Cotizacion": fecha_ultima_cotiz,
                "ISIN": isin,
                "Ticker": ticker,
                "Bolsa": inst["bolsa"],
                "Nombre": inst["nombre"],
                "Tipo_Instrumento": inst["tipo_instrumento"],
                "Es_UCITS": inst["es_ucits"],
                "Clase_Activo": inst["clase_activo"],
                "Estado_Cartera": inst["estado"],
                "TER": inst["ter"],
                "Moneda": moneda,
                "Precio": precio,
                "Var_5_Sesiones_pct": var_5_ses,
                "Var_21_Sesiones_pct": var_21_ses,
                "SMA_50": sma_50,
                "SMA_200": sma_200,
                "Dist_SMA200_pct": dist_sma200,
                "RSI_14": rsi_14,
                "Volatilidad_Hist_Anual_90ses_pct": vol_hist_90_ses,
                "Max_Drawdown_1Y_pct": max_dd_1y,
                "Tendencia": tendencia,
                "Estado_Dato": estado_dato,
                "Validacion": validacion,
            })

            etiqueta_ucits = "UCITS (Irlanda)" if inst["es_ucits"] else f"NO UCITS — {inst['tipo_instrumento']} ({inst['domicilio']})"

            resumen_md.append(
                f"## {ticker} — {inst['nombre']} (ISIN: {isin}) [{inst['estado']}]\n"
                f"- **Clasificación y Ficha:** {etiqueta_ucits} | {inst['clase_activo']} | Gestora: {inst['gestora']} | {inst['politica']} | {inst['respaldo']} | TER: {inst['ter']}\n"
                f"- **Cotización ({fecha_ultima_cotiz} | {inst['bolsa']}):** {moneda} {precio} (5 ses.: {var_5_ses}% | 21 ses.: {var_21_ses}%) | RSI(14) Wilder: {rsi_14}\n"
                f"- **Régimen de Tendencia:** {tendencia} | SMA50: {sma_50} | SMA200: {sma_200} (Dist. SMA200: {dist_sma200}%)\n"
                f"- **Riesgo Histórico (1Y):** Volatilidad histórica anualizada (90 sesiones): {vol_hist_90_ses}% | Max Drawdown 1Y: {max_dd_1y}%\n"
                f"- **Calidad del Dato:** {validacion}\n"
            )

        except Exception as e:
            filas.append({
                "Fecha_Ejecucion": hoy_str,
                "Fecha_Ultima_Cotizacion": None,
                "ISIN": isin,
                "Ticker": ticker,
                "Bolsa": inst["bolsa"],
                "Nombre": inst["nombre"],
                "Tipo_Instrumento": inst["tipo_instrumento"],
                "Es_UCITS": inst["es_ucits"],
                "Clase_Activo": inst["clase_activo"],
                "Estado_Cartera": inst["estado"],
                "TER": inst["ter"],
                "Moneda": moneda,
                "Precio": np.nan,
                "Var_5_Sesiones_pct": np.nan,
                "Var_21_Sesiones_pct": np.nan,
                "SMA_50": np.nan,
                "SMA_200": np.nan,
                "Dist_SMA200_pct": np.nan,
                "RSI_14": np.nan,
                "Volatilidad_Hist_Anual_90ses_pct": np.nan,
                "Max_Drawdown_1Y_pct": np.nan,
                "Tendencia": "NO DISPONIBLE",
                "Estado_Dato": "ERROR",
                "Validacion": f"ERROR: {e}",
            })

            resumen_md.append(
                f"## {ticker} — {inst['nombre']} (ISIN: {isin}) [{inst['estado']}]\n"
                f"- **ESTADO_DATO: ERROR DE DESCARGA**\n"
                f"- **Detalle técnico:** {e}\n"
                f"- **Instrucción de análisis:** No utilizar este instrumento para evaluar señales hasta restablecer la fuente.\n"
            )

    df_nuevo = pd.DataFrame(filas)
    csv_path = "ucits_metrics.csv"
    if os.path.exists(csv_path):
        df_ant = pd.read_csv(csv_path)
        if "Fecha_Ejecucion" in df_ant.columns:
            df_ant = df_ant[df_ant["Fecha_Ejecucion"] != hoy_str]
        df_final = pd.concat([df_ant, df_nuevo], ignore_index=True)
    else:
        df_final = df_nuevo

    df_final.to_csv(csv_path, index=False, encoding="utf-8")

    with open("ucits_briefing.md", "w", encoding="utf-8") as f:
        f.write("\n".join(resumen_md))


if __name__ == "__main__":
    main()
