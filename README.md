# FVP Jump Profile (Samozino method)

Aplicación de escritorio (Tkinter) para calcular el **perfil Fuerza-Velocidad** en salto vertical (Squat Jump con cargas crecientes) según el método de **Samozino et al. (2008-2016)**.

![status](https://img.shields.io/badge/status-functional-brightgreen) ![python](https://img.shields.io/badge/python-3.9%2B-blue)

## Características

- Interfaz con pestañas: **Datos / Resultados / Ayuda** (instrucciones integradas).
- Cálculo de `Fo`, `Vo`, `Pmax`, `Sfv`, `Sfv_opt`, **FVimb (% del óptimo)** y `r²`.
- Recomendación automática: *Well balanced (±10%) / Déficit de fuerza / Déficit de velocidad*.
- Gráficos F-v (con recta de regresión + recta óptima + banda ±10%) y P-v.
- **Validación inteligente**: detecta cm vs m, Hpo fuera de rango, CV>5% entre intentos, mínimo de condiciones.
- **Arquetipos de atleta** precargados (sprinter, saltador equilibrado, jugador de equipo, halterófilo, recreativo).
- Guardar/cargar sesión en JSON.
- Exportar informe a **PDF** y **Excel**.

## Instalación

Requiere Python 3.9+.

```powershell
pip install -r requirements.txt
```

## Uso

```powershell
python fvp_app.py
```

O usa el lanzador en Windows:

```powershell
.\run.bat
```

1. En **Datos**, introduce: atleta, body mass (kg), Hpo (m), α (90° por defecto) y al menos 2-6 condiciones de carga (3 intentos por carga, en metros).
2. Pulsa **Calcular >>**.
3. Revisa los KPI, gráficos y recomendación en **Resultados**.
4. Exporta a PDF o Excel si lo necesitas.

> Atajo: usa el desplegable **Arquetipo** en la barra superior para cargar ejemplos calibrados.

## Fórmulas clave

```
F = m_total · g · (Hmax / Hpo + 1)
V = √(g · Hmax / 2)
Vo = -Fo / Sfv     Pmax = Fo · Vo / 4
Sfv_opt:  Samozino et al. 2012 (depende de Pmax/kg, Hpo, α)
FVimb = Sfv / Sfv_opt   (1.0 = óptimo)
```

## Referencias

- Samozino P. et al. *A simple method for measuring force, velocity and power output during squat jump.* J Biomech 2008.
- Samozino P. et al. *Optimal Force-Velocity Profile in Ballistic Movements—Altius.* MSSE 2012.
- Samozino P. et al. *Force-Velocity Profile: Imbalance Determination and Effect on Lower-Limb Ballistic Performance.* Int J Sports Med 2014.
- Samozino P. et al. *Interpreting Power-Force-Velocity Profiles for Individualized and Specific Training.* IJSPP 2016.

## Licencia

MIT
