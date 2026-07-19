import streamlit as st
import pandas as pd
import requests
import datetime
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error
import plotly.express as px
import plotly.graph_objects as go
import io

st.set_page_config(
    page_title="JumpPredict - Aforo IA",
    page_icon="🚀",
    layout="wide"
)

# Inicializar variables de estado (memoria de la aplicación)
if 'modelo' not in st.session_state:
    st.session_state.modelo = None
if 'df_historico' not in st.session_state:
    st.session_state.df_historico = None
if 'coordenadas' not in st.session_state:
    # Coordenadas por defecto (Tui, Pontevedra)
    st.session_state.coordenadas = {'lat': 42.0471, 'lon': -8.6477, 'nombre': 'Tui, Galicia, Spain'}

@st.cache_data(ttl=3600) # Guardar en caché 1 hora para no saturar la API
def buscar_coordenadas(ciudad):
    """Busca latitud y longitud de una ciudad usando una API gratuita."""
    url = f"https://geocoding-api.open-meteo.com/v1/search?name={ciudad}&count=5&language=es&format=json"
    try:
        response = requests.get(url).json()
        if 'results' in response:
            return response['results']
        return []
    except:
        return []

@st.cache_data(ttl=3600)
def obtener_clima(lat, lon, start_date, end_date):
    """Obtiene datos históricos o previsiones de clima de Open-Meteo."""
    url = f"https://archive-api.open-meteo.com/v1/archive?latitude={lat}&longitude={lon}&start_date={start_date}&end_date={end_date}&daily=temperature_2m_max,precipitation_sum&timezone=Europe%2FMadrid"
    
    # Si la fecha es muy reciente o futura, la API de archivo falla. Usamos la API de forecast.
    hoy = datetime.date.today()
    fecha_fin = datetime.datetime.strptime(end_date, "%Y-%m-%d").date()
    
    if fecha_fin >= hoy - datetime.timedelta(days=2):
        url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&start_date={start_date}&end_date={end_date}&daily=temperature_2m_max,precipitation_sum&timezone=Europe%2FMadrid"
    
    try:
        response = requests.get(url).json()
        if 'daily' in response:
            return pd.DataFrame({
                'Fecha': response['daily']['time'],
                'Temp_Max': response['daily']['temperature_2m_max'],
                'Lluvia_mm': response['daily']['precipitation_sum']
            })
    except Exception as e:
        st.error(f"Error al conectar con la API del clima: {e}")
    return pd.DataFrame()

def generar_plantilla_excel():
    """Genera la plantilla base para que el usuario suba sus datos."""
    df_plantilla = pd.DataFrame(columns=['Fecha', 'Aforo_Total', 'Festivo_Escolar', 'Hay_Oferta', 'Cumples_Reservados'])
    df_plantilla.loc[0] = ['2023-01-01', 150, 1, 0, 4]
    df_plantilla.loc[1] = ['2023-01-02', 80, 0, 1, 0]
    
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='xlsxwriter') as writer:
        df_plantilla.to_excel(writer, index=False, sheet_name='Histórico')
    return buffer.getvalue()

st.sidebar.title("🚀 JumpPredict")
st.sidebar.markdown("---")
menu = st.sidebar.radio("Navegación", ["🔮 Predicción de Aforo", "📊 Panel de Estadísticas", "⚙️ Configuración e IA"])
st.sidebar.markdown("---")
st.sidebar.info(f"📍 Ubicación actual:\n**{st.session_state.coordenadas['nombre']}**")

if menu == "⚙️ Configuración e IA":
    st.header("⚙️ Configuración del Sistema")
    st.markdown("Sube tu histórico de clientes para enseñar a la Inteligencia Artificial.")
    
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.subheader("1. Ubicación del Local")
        ciudad_busqueda = st.text_input("Busca tu ciudad (Ej: Madrid, Tui, Vigo)")
        if st.button("Buscar"):
            resultados = buscar_coordenadas(ciudad_busqueda)
            if resultados:
                opciones = {f"{r['name']} ({r.get('admin1', '')}, {r['country']})": {'lat': r['latitude'], 'lon': r['longitude'], 'nombre': r['name']} for r in resultados}
                seleccion = st.selectbox("Selecciona la correcta:", list(opciones.keys()))
                if st.button("Guardar Ubicación"):
                    st.session_state.coordenadas = opciones[seleccion]
                    st.success(f"Ubicación guardada: {seleccion}")
                    st.rerun()
            else:
                st.warning("Ciudad no encontrada.")

    with col2:
        st.subheader("2. Cargar Datos Históricos")
        st.download_button(
            label="⬇️ Descargar Plantilla Excel Base",
            data=generar_plantilla_excel(),
            file_name="plantilla_aforo.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        
        archivo_subido = st.file_uploader("Sube tu archivo relleno (Excel o CSV)", type=['xlsx', 'csv'])
        
        if archivo_subido is not None:
            if st.button("Procesar y Entrenar IA"):
                with st.spinner("Leyendo archivo..."):
                    try:
                        if archivo_subido.name.endswith('.csv'):
                            df = pd.read_csv(archivo_subido)
                        else:
                            df = pd.read_excel(archivo_subido)
                        
                        # Comprobar columnas
                        columnas_req = ['Fecha', 'Aforo_Total', 'Festivo_Escolar', 'Hay_Oferta', 'Cumples_Reservados']
                        if not all(col in df.columns for col in columnas_req):
                            st.error(f"El archivo debe tener exactamente estas columnas: {', '.join(columnas_req)}")
                        else:
                            st.info("Descargando el clima histórico de internet para estas fechas... Esto puede tardar unos segundos.")
                            # Obtener clima histórico
                            fecha_inicio = df['Fecha'].min()
                            fecha_fin = df['Fecha'].max()
                            df_clima = obtener_clima(st.session_state.coordenadas['lat'], st.session_state.coordenadas['lon'], fecha_inicio, fecha_fin)
                            
                            if not df_clima.empty:
                                # Unir datos locales con el clima de internet
                                df = pd.merge(df, df_clima, on='Fecha', how='left')
                                # Rellenar nulos del clima por si la API falla algún día
                                df.fillna({'Temp_Max': 20, 'Lluvia_mm': 0}, inplace=True)
                                
                                # Calcular Fin de Semana
                                df['Fecha_dt'] = pd.to_datetime(df['Fecha'])
                                df['Fin_De_Semana'] = df['Fecha_dt'].dt.dayofweek.apply(lambda x: 1 if x >= 5 else 0)
                                
                                # Entrenar el modelo
                                st.info("🧠 Entrenando la Inteligencia Artificial...")
                                X = df[['Temp_Max', 'Lluvia_mm', 'Festivo_Escolar', 'Fin_De_Semana', 'Cumples_Reservados', 'Hay_Oferta']]
                                y = df['Aforo_Total']
                                
                                modelo = RandomForestRegressor(n_estimators=100, random_state=42)
                                modelo.fit(X, y)
                                
                                # Guardar en memoria
                                st.session_state.modelo = modelo
                                st.session_state.df_historico = df
                                
                                st.success("✅ ¡IA entrenada con éxito! Ya puedes ir a predecir.")
                                
                    except Exception as e:
                        st.error(f"Error procesando el archivo: {e}")

elif menu == "🔮 Predicción de Aforo":
    st.header("🔮 Predicción Inteligente de Aforo")
    
    if st.session_state.modelo is None:
        st.warning("⚠️ La Inteligencia Artificial aún no ha sido entrenada. Ve a 'Configuración e IA' y sube tu histórico de datos.")
    else:
        st.markdown("Selecciona una fecha y ajusta la agenda para calcular la estimación.")
        
        col_fecha, col_clima = st.columns([1, 2])
        with col_fecha:
            fecha_calc = st.date_input("Fecha a predecir", datetime.date.today() + datetime.timedelta(days=1))
        
        # Descargar clima automático para la fecha seleccionada
        fecha_str = fecha_calc.strftime("%Y-%m-%d")
        df_clima_futuro = obtener_clima(st.session_state.coordenadas['lat'], st.session_state.coordenadas['lon'], fecha_str, fecha_str)
        
        temp_api, lluvia_api = 20.0, 0.0 # Valores por defecto por si falla internet
        if not df_clima_futuro.empty:
            temp_api = float(df_clima_futuro['Temp_Max'].iloc[0])
            lluvia_api = float(df_clima_futuro['Lluvia_mm'].iloc[0])
            
        with col_clima:
            st.info(f"☁️ Clima de internet para {st.session_state.coordenadas['nombre']}: **{temp_api}ºC** y **{lluvia_api}mm** de lluvia.")
        
        st.markdown("### 📋 Agenda del Local")
        col1, col2, col3 = st.columns(3)
        with col1:
            cumples = st.number_input("Cumpleaños Reservados", min_value=0, value=2, step=1)
        with col2:
            festivo = st.checkbox("¿Es día No Lectivo/Festivo?")
        with col3:
            oferta = st.checkbox("¿Hay Oferta o Promoción?")
            
        if st.button("⚡ Calcular Aforo", use_container_width=True, type="primary"):
            es_finde = 1 if fecha_calc.weekday() >= 5 else 0
            
            # Preparar los datos tal y como los espera el modelo
            datos_prediccion = pd.DataFrame({
                'Temp_Max': [temp_api],
                'Lluvia_mm': [lluvia_api],
                'Festivo_Escolar': [1 if festivo else 0],
                'Fin_De_Semana': [es_finde],
                'Cumples_Reservados': [cumples],
                'Hay_Oferta': [1 if oferta else 0]
            })
            
            # Predicción
            prediccion = st.session_state.modelo.predict(datos_prediccion)[0]
            
            # Mostrar resultado visual
            st.markdown("---")
            st.markdown("<h3 style='text-align: center;'>Aforo Estimado</h3>", unsafe_allow_html=True)
            
            # Color basado en el aforo (suponiendo local de max ~350)
            color = "green"
            estado = "Ocupación Baja (Día tranquilo)"
            if prediccion > 100: color = "blue"; estado = "Ocupación Media (Flujo constante)"
            if prediccion > 200: color = "orange"; estado = "Ocupación Alta (Reforzar personal)"
            if prediccion > 280: color = "red"; estado = "¡Riesgo de Lleno! (Controlar accesos)"
                
            st.markdown(f"<h1 style='text-align: center; color: {color}; font-size: 5rem;'>{int(prediccion)}</h1>", unsafe_allow_html=True)
            st.markdown(f"<p style='text-align: center; font-size: 1.2rem; color: gray;'>{estado}</p>", unsafe_allow_html=True)

elif menu == "📊 Panel de Estadísticas":
    st.header("📊 Panel Analítico del Negocio")
    
    if st.session_state.df_historico is None:
        st.warning("⚠️ Sube tu histórico en 'Configuración' para ver las estadísticas de tu negocio.")
    else:
        df = st.session_state.df_historico.copy()
        
        # Métricas generales
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Aforo Medio Diario", f"{int(df['Aforo_Total'].mean())}")
        col2.metric("Aforo Máximo Histórico", f"{int(df['Aforo_Total'].max())}")
        col3.metric("Días Registrados", f"{len(df)}")
        dias_lluvia = len(df[df['Lluvia_mm'] > 1])
        col4.metric("Días con Lluvia", f"{dias_lluvia}")
        
        st.markdown("---")
        
        # Gráficos interactivos
        col_graf1, col_graf2 = st.columns(2)
        
        with col_graf1:
            st.subheader("Impacto del Clima en el Aforo")
            # Relación Lluvia vs Aforo
            df['Tipo_Dia'] = df['Lluvia_mm'].apply(lambda x: 'Día de Lluvia' if x > 1 else 'Día Seco')
            fig1 = px.box(df, x="Tipo_Dia", y="Aforo_Total", color="Tipo_Dia", title="Aforo en días secos vs lluviosos")
            st.plotly_chart(fig1, use_container_width=True)
            
        with col_graf2:
            st.subheader("Impacto de la Agenda")
            # Relación Fines de semana y Festivos
            df['Categoria_Dia'] = "Día Laborable"
            df.loc[df['Fin_De_Semana'] == 1, 'Categoria_Dia'] = "Fin de Semana"
            df.loc[df['Festivo_Escolar'] == 1, 'Categoria_Dia'] = "Festivo Escolar"
            
            media_por_categoria = df.groupby('Categoria_Dia')['Aforo_Total'].mean().reset_index()
            fig2 = px.bar(media_por_categoria, x='Categoria_Dia', y='Aforo_Total', title="Aforo medio por tipo de día", color='Categoria_Dia')
            st.plotly_chart(fig2, use_container_width=True)
            
        # Gráfico histórico lineal
        st.subheader("Evolución Histórica Completa")
        # Asegurar que la fecha es datetime para plotear bien
        df['Fecha_Plot'] = pd.to_datetime(df['Fecha'])
        df_sorted = df.sort_values('Fecha_Plot')
        fig3 = px.line(df_sorted, x='Fecha_Plot', y='Aforo_Total', title="Histórico de Aforo en el tiempo")
        # Suavizar línea con media móvil de 7 días para ver tendencias
        df_sorted['Media_Móvil'] = df_sorted['Aforo_Total'].rolling(window=7).mean()
        fig3.add_trace(go.Scatter(x=df_sorted['Fecha_Plot'], y=df_sorted['Media_Móvil'], mode='lines', name='Media 7 días', line=dict(color='red', dash='dot')))
        
        st.plotly_chart(fig3, use_container_width=True)
