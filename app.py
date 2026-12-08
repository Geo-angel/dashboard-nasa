from datetime import date, timedelta

import pandas as pd
import plotly.express as px
import requests
import streamlit as st

GRIS = "#B9C3D1"
AZUL = "#1C4C9A"
NARANJA = "#E69F00"
CIELO = "#56B4E9"
VERDE = "#009E73"
AZUL_OSCURO = "#0072B2"

URL = "https://api.nasa.gov/neo/rest/v1/feed"
INICIO = date(2026, 9, 1)
SEMANAS = 8
KM_LUNA = 384_400
CLASES = ["< 50 m", "50–100 m", "100–200 m", "200–500 m", "> 500 m"]

st.set_page_config(page_title="Asteroides cercanos a la Tierra", page_icon="☄️", layout="wide")


def leer_token():
    try:
        token = str(st.secrets["mi_token"]).strip()
    except Exception:
        return None
    return token or None


def aplanar(asteroides_por_dia):
    filas = []
    for fecha, lista in asteroides_por_dia.items():
        for a in lista:
            ap = a["close_approach_data"][0]
            filas.append(
                {
                    "id": a["id"],
                    "nombre": a["name"].strip("()"),
                    "fecha": fecha,
                    "diametro_m": (
                        a["estimated_diameter"]["meters"]["estimated_diameter_min"]
                        + a["estimated_diameter"]["meters"]["estimated_diameter_max"]
                    )
                    / 2,
                    "velocidad_kms": ap["relative_velocity"]["kilometers_per_second"],
                    "distancia_km": ap["miss_distance"]["kilometers"],
                    "peligroso": a["is_potentially_hazardous_asteroid"],
                }
            )
    df = pd.DataFrame(filas)
    if df.empty:
        return df
    for c in ["diametro_m", "velocidad_kms", "distancia_km"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df.dropna().drop_duplicates(subset=["id", "fecha"]).reset_index(drop=True)
    df["distancia_lunar"] = df["distancia_km"] / KM_LUNA
    df["tipo"] = df["peligroso"].map({True: "Potencialmente peligroso", False: "No peligroso"})
    df["tamano"] = pd.cut(
        df["diametro_m"], bins=[0, 50, 100, 200, 500, float("inf")], labels=CLASES, right=False
    ).astype(str)
    return df


@st.cache_data(ttl=3600, show_spinner="Consultando la API de la NASA…")
def consultar(_token, inicio, semanas):
    por_dia = {}
    for i in range(semanas):
        ini = inicio + timedelta(days=7 * i)
        fin = ini + timedelta(days=6)
        try:
            r = requests.get(
                URL,
                params={"start_date": ini.isoformat(), "end_date": fin.isoformat(), "api_key": _token},
                timeout=30,
            )
        except requests.RequestException as e:
            raise RuntimeError(f"No hubo conexión con la API de la NASA ({type(e).__name__}).")
        if r.status_code in (401, 403):
            raise RuntimeError("La NASA rechazó la llave (error 401/403). Revisa el token en Secrets.")
        if r.status_code == 429:
            raise RuntimeError("Se agotó el límite de la API (2,000 consultas por hora). Intenta más tarde.")
        if r.status_code != 200:
            raise RuntimeError(f"La API respondió con el código {r.status_code}.")
        if "json" not in r.headers.get("Content-Type", "").lower():
            raise RuntimeError("La API no devolvió JSON.")
        try:
            por_dia.update(r.json()["near_earth_objects"])
        except (ValueError, KeyError):
            raise RuntimeError("La respuesta de la API no tiene el formato esperado.")
    df = aplanar(por_dia)
    if df.empty:
        raise RuntimeError("La API no devolvió asteroides para este periodo.")
    return df


def mostrar(fig, x_titulo, y_titulo, titulo, leyenda=False):
    fig.update_layout(
        template="plotly_white",
        title=dict(text=titulo, font=dict(size=15)),
        xaxis_title=x_titulo,
        yaxis_title=y_titulo,
        showlegend=leyenda,
        legend=dict(orientation="h", y=-0.25, title=None),
        margin=dict(t=60, b=40, l=10, r=10),
    )
    st.plotly_chart(fig, width="stretch", theme=None)


token = leer_token()
if token is None:
    st.error("Falta el token de la NASA. Agrégalo como `mi_token` en `.streamlit/secrets.toml` (local) o en Secrets (Streamlit Cloud).")
    st.stop()
if len(token) != 40 or not token.isalnum():
    st.error("El token de la NASA no tiene el formato esperado (40 letras y números). Revisa `mi_token`.")
    st.stop()

try:
    datos = consultar(token, INICIO, SEMANAS)
except RuntimeError as e:
    st.error(str(e))
    st.stop()

st.title("Asteroides cercanos a la Tierra")
st.caption("Fuente: NASA NeoWs (api.nasa.gov) · Herramientas de Visualización · UPQ")

st.sidebar.header("Filtros")
fmin, fmax = datos["fecha"].min().date(), datos["fecha"].max().date()
rango = st.sidebar.date_input("Rango de fechas", value=(fmin, fmax), min_value=fmin, max_value=fmax)
if not (isinstance(rango, (tuple, list)) and len(rango) == 2):
    st.info("Elige también la fecha final del rango.")
    st.stop()
tamanos = st.sidebar.multiselect("Tamaño del asteroide", CLASES, default=CLASES)
tipo = st.sidebar.radio("Tipo", ["Todos", "Solo potencialmente peligrosos", "Solo no peligrosos"])

df = datos[(datos["fecha"].dt.date >= rango[0]) & (datos["fecha"].dt.date <= rango[1])]
df = df[df["tamano"].isin(tamanos)]
if tipo == "Solo potencialmente peligrosos":
    df = df[df["peligroso"]]
elif tipo == "Solo no peligrosos":
    df = df[~df["peligroso"]]

if df.empty:
    st.warning("No hay asteroides con los filtros elegidos. Amplía el rango de fechas o los tamaños.")
    st.stop()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Asteroides", f"{len(df):,}")
k2.metric("Potencialmente peligrosos", f"{int(df['peligroso'].sum()):,} ({df['peligroso'].mean():.0%})")
k3.metric("Diámetro mediano", f"{df['diametro_m'].median():.0f} m")
k4.metric("Paso más cercano (distancias a la Luna)", f"{df['distancia_lunar'].min():.1f}")

c1, c2 = st.columns(2)
c3, c4 = st.columns(2)

with c1:
    med = df["diametro_m"].median()
    mayor = df["diametro_m"].max()
    fig = px.histogram(df, x="diametro_m", nbins=40, log_y=True, color_discrete_sequence=[AZUL])
    fig.add_vline(x=med, line_dash="dash", line_color=NARANJA, annotation_text=f"mediana {med:.0f} m")
    mostrar(fig, "Diámetro estimado (m)", "Asteroides (escala log)",
            f"La mitad mide menos de {med:.0f} m; el mayor, {mayor:,.0f} m")

with c2:
    por_tipo = df.groupby("tipo")["diametro_m"].median()
    if len(por_tipo) == 2:
        razon = por_tipo["Potencialmente peligroso"] / por_tipo["No peligroso"]
        titulo = (f"Los peligrosos miden {razon:.1f} veces más que el resto"
                  if razon >= 1 else f"Los peligrosos miden menos que el resto ({razon:.1f} veces)")
    else:
        titulo = f"Solo hay asteroides «{por_tipo.index[0].lower()}» con estos filtros"
    fig = px.box(df, x="tipo", y="diametro_m", color="tipo", log_y=True,
                 color_discrete_map={"No peligroso": GRIS, "Potencialmente peligroso": AZUL})
    mostrar(fig, "Tipo de asteroide", "Diámetro estimado (m, escala log)", titulo)

with c3:
    if len(df) > 2 and df["velocidad_kms"].nunique() > 1 and df["distancia_lunar"].nunique() > 1:
        r = df["distancia_lunar"].corr(df["velocidad_kms"])
        fuerza = "débil" if abs(r) < 0.3 else "moderada" if abs(r) < 0.6 else "fuerte"
        titulo = f"Distancia y velocidad: relación {fuerza} (r = {r:.2f})"
    else:
        titulo = "Pocos datos para medir la relación entre distancia y velocidad"
    fig = px.scatter(df, x="distancia_lunar", y="velocidad_kms", color="tipo", opacity=0.75,
                     hover_data=["nombre", "fecha"],
                     color_discrete_map={"No peligroso": GRIS, "Potencialmente peligroso": AZUL})
    mostrar(fig, "Distancia de paso (× distancia Tierra–Luna)", "Velocidad relativa (km/s)", titulo, leyenda=True)

with c4:
    dias = pd.date_range(rango[0], rango[1])
    por_dia = df.groupby("fecha").size().reindex(dias, fill_value=0).rename_axis("fecha").reset_index(name="asteroides")
    pico = por_dia.loc[por_dia["asteroides"].idxmax()]
    fig = px.line(por_dia, x="fecha", y="asteroides", markers=True, color_discrete_sequence=[AZUL])
    fig.add_annotation(x=pico["fecha"], y=pico["asteroides"], text=f"pico: {int(pico['asteroides'])}",
                       showarrow=True, arrowhead=2, ay=-30)
    mostrar(fig, "Fecha del paso", "Asteroides por día",
            f"Pasan de {int(por_dia['asteroides'].min())} a {int(pico['asteroides'])} asteroides por día")

with st.expander("Ver datos"):
    st.dataframe(
        df[["fecha", "nombre", "tipo", "tamano", "diametro_m", "velocidad_kms", "distancia_lunar"]]
        .sort_values("distancia_lunar"),
        width="stretch", hide_index=True,
    )
