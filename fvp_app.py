"""
FVP Jump Profile - Aplicacion de escritorio (Tkinter)
=====================================================
Calcula el perfil Fuerza-Velocidad en salto vertical (Squat Jump con cargas)
segun el metodo de Samozino (2008, 2012, 2014).

Entradas por ensayo:
    - Masa adicional (kg)
    - 3 alturas de salto (m)  -> se toma la mejor (Hmax)

Entradas globales:
    - Body mass (kg)
    - Hpo (push-off distance, m)
    - alpha (angulo de empuje, grados; 90 = vertical puro)

Salidas:
    Fo (N, N/kg), Vo (m/s), Pmax (W, W/kg), Sfv, Sfv_opt, FVimb (% del optimo),
    recomendacion (Force / Velocity / Well balanced ±10%), r^2.

Funciones extra:
    - Graficos F-v y P-v embebidos
    - Guardar / cargar sesion en JSON
    - Exportar informe PDF (matplotlib) y Excel (openpyxl)

Autor: generado con asistencia de IA. No tocar GFORCE_Pro_v11.
"""

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
import matplotlib
matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.backends.backend_pdf import PdfPages

# Estilo grafico unificado
plt.style.use("seaborn-v0_8-whitegrid")
matplotlib.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.titlesize": 11,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
    "axes.edgecolor": "#444",
    "axes.linewidth": 0.8,
    "xtick.labelsize": 9,
    "ytick.labelsize": 9,
    "legend.fontsize": 9,
    "legend.frameon": True,
    "legend.framealpha": 0.9,
    "figure.facecolor": "white",
    "axes.facecolor": "#fafbfc",
    "grid.color": "#dde",
    "grid.linewidth": 0.6,
})

# Paleta
COL_BG       = "#f4f6f9"
COL_CARD     = "#ffffff"
COL_ACCENT   = "#2563eb"
COL_ACCENT2  = "#16a34a"
COL_WARN     = "#dc2626"
COL_MUTED    = "#6b7280"
COL_OK       = "#15803d"
COL_MEAS     = "#1f77b4"
COL_FIT      = "#1f77b4"
COL_OPT      = "#16a34a"
COL_POWER    = "#d62728"

G = 9.81
N_TRIALS = 6  # numero de condiciones de carga

# Rangos plausibles para validacion
RANGE_BM    = (25.0, 200.0)
RANGE_HPO   = (0.20, 0.55)
RANGE_ALPHA = (10.0, 90.0)
RANGE_HMAX  = (0.05, 0.90)
RANGE_ADD   = (0.0, 200.0)


# --------------------------------------------------------------------------- #
# MODELO
# --------------------------------------------------------------------------- #

@dataclass
class Trial:
    add_mass: float = 0.0          # masa adicional (kg)
    h1: Optional[float] = None     # 3 saltos (m)
    h2: Optional[float] = None
    h3: Optional[float] = None

    @property
    def hmax(self) -> Optional[float]:
        vals = [v for v in (self.h1, self.h2, self.h3) if v is not None and v > 0]
        return max(vals) if vals else None


@dataclass
class Session:
    athlete: str = ""
    date: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    body_mass: float = 0.0    # kg
    hpo: float = 0.0          # m
    alpha_deg: float = 90.0   # angulo de empuje
    trials: List[Trial] = field(default_factory=lambda: [Trial() for _ in range(N_TRIALS)])

    # ---- calculo --------------------------------------------------------- #
    def compute(self) -> "FVPResult":
        F, V, P, mtot, hmax_list = [], [], [], [], []
        for t in self.trials:
            h = t.hmax
            if h is None or h <= 0:
                continue
            m_total = self.body_mass + t.add_mass
            if m_total <= 0 or self.hpo <= 0:
                continue
            f = m_total * G * (h / self.hpo + 1.0)
            v = math.sqrt(G * h / 2.0)
            F.append(f)
            V.append(v)
            P.append(f * v)
            mtot.append(m_total)
            hmax_list.append(h)

        if len(F) < 2:
            raise ValueError("Se necesitan al menos 2 condiciones validas para la regresion.")

        F_arr = np.array(F)
        V_arr = np.array(V)

        # Regresion lineal F = Fo + Sfv * V    (Sfv negativa)
        slope, intercept = np.polyfit(V_arr, F_arr, 1)
        Sfv = float(slope)
        Fo = float(intercept)
        Vo = -Fo / Sfv if Sfv != 0 else float("nan")
        Pmax = Fo * Vo / 4.0

        # r^2
        F_pred = slope * V_arr + intercept
        ss_res = np.sum((F_arr - F_pred) ** 2)
        ss_tot = np.sum((F_arr - F_arr.mean()) ** 2)
        r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else float("nan")

        # Sfv optima (Samozino 2012). Resolucion por raices del polinomio.
        Pmax_kg = Pmax / self.body_mass if self.body_mass > 0 else float("nan")
        Sfv_kg = Sfv / self.body_mass if self.body_mass > 0 else float("nan")
        sfv_opt_kg = optimal_sfv(Pmax_kg, self.hpo, self.alpha_deg)
        fvimb_ratio = Sfv_kg / sfv_opt_kg if sfv_opt_kg else float("nan")
        fvimb_pct = abs(1.0 - fvimb_ratio) * 100.0

        if abs(1.0 - fvimb_ratio) <= 0.10:
            reco = "Well balanced (±10% del optimo)"
        elif fvimb_ratio < 1:
            reco = "Deficit de FUERZA -> entrenar fuerza"
        else:
            reco = "Deficit de VELOCIDAD -> entrenar velocidad"

        return FVPResult(
            F=F_arr, V=V_arr, P=np.array(P),
            mtot=np.array(mtot), hmax=np.array(hmax_list),
            Fo=Fo, Vo=Vo, Sfv=Sfv, Pmax=Pmax,
            Fo_kg=Fo / self.body_mass if self.body_mass > 0 else float("nan"),
            Pmax_kg=Pmax_kg, Sfv_kg=Sfv_kg,
            Sfv_opt_kg=sfv_opt_kg,
            FVimb_ratio=fvimb_ratio, FVimb_pct=fvimb_pct,
            recommendation=reco, r2=r2,
        )


@dataclass
class FVPResult:
    F: np.ndarray
    V: np.ndarray
    P: np.ndarray
    mtot: np.ndarray
    hmax: np.ndarray
    Fo: float
    Vo: float
    Sfv: float
    Pmax: float
    Fo_kg: float
    Pmax_kg: float
    Sfv_kg: float
    Sfv_opt_kg: float
    FVimb_ratio: float
    FVimb_pct: float
    recommendation: str
    r2: float


def optimal_sfv(Pmax_kg: float, hpo: float, alpha_deg: float) -> float:
    """
    Sfv optima segun Samozino 2012 (formulacion del Excel original).
    Devuelve Sfv_opt en N.s/m/kg (negativa).
    """
    if Pmax_kg <= 0 or hpo <= 0:
        return float("nan")
    g_alpha = G * math.sin(math.radians(alpha_deg))
    Pm = Pmax_kg
    h = hpo
    a = g_alpha
    # Termino cubico interno (S en el Excel, complejo si discriminante <0)
    disc = 2 * a**3 * h**9 * Pm**6 + 27 * h**8 * Pm**8
    if disc < 0:
        return float("nan")
    inner = (-(a**6) * h**6 - 18 * a**3 * h**5 * Pm**2
             - 54 * h**4 * Pm**4
             + 6 * math.sqrt(3) * math.sqrt(disc))
    # raiz cubica real (admite valores negativos)
    S = math.copysign(abs(inner) ** (1.0 / 3.0), inner)
    sfv_opt = (-(a**2) / (3 * Pm)
               - (-(a**4) * h**4 - 12 * a * h**3 * Pm**2) / (3 * h**2 * Pm * S)
               + S / (3 * h**2 * Pm))
    return float(sfv_opt)


# --------------------------------------------------------------------------- #
# ARQUETIPOS DE ATLETAS (datos representativos de la literatura)
# --------------------------------------------------------------------------- #

ARCHETYPES: dict = {
    "Sprinter (deficit de fuerza)": dict(
        athlete="Sprinter ejemplo",
        body_mass=78.0, hpo=0.40, alpha_deg=90.0,
        # Fo/kg=25, Sfv/kg=-8 -> Vo=3.12, Pmax/kg=19.5, FVimb~56% (deficit fuerza)
        trials=[
            (0,   0.255, 0.250, 0.245),
            (20,  0.173, 0.168, 0.163),
            (40,  0.113, 0.108, 0.103),
            (60,  0.069, 0.064, 0.059),
            (80,  0.036, 0.031, 0.026),
            (100, 0.012, 0.007, 0.005),
        ],
        note="Vo alta, Fo baja -> velocity-oriented. FVimb~56% del optimo (deficit de fuerza marcado).",
    ),
    "Saltador vertical (equilibrado)": dict(
        athlete="Saltador ejemplo",
        body_mass=82.0, hpo=0.42, alpha_deg=90.0,
        # Fo/kg=36, Sfv/kg=-14 -> Vo=2.57, Pmax/kg=23.1, FVimb~102% (well balanced)
        trials=[
            (0,   0.343, 0.338, 0.333),
            (20,  0.267, 0.262, 0.257),
            (40,  0.209, 0.204, 0.199),
            (60,  0.162, 0.157, 0.152),
            (80,  0.124, 0.119, 0.114),
            (100, 0.093, 0.088, 0.083),
        ],
        note="Perfil ~equilibrado (FVimb~102%, dentro de la banda ±10%).",
    ),
    "Jugador de equipo (futbol/basket)": dict(
        athlete="Jugador ejemplo",
        body_mass=75.0, hpo=0.38, alpha_deg=90.0,
        # Fo/kg=28, Sfv/kg=-10 -> Vo=2.80, Pmax/kg=19.6, FVimb~69% (deficit fuerza moderado)
        trials=[
            (0,  0.264, 0.259, 0.254),
            (15, 0.202, 0.197, 0.192),
            (30, 0.154, 0.149, 0.144),
            (45, 0.116, 0.111, 0.106),
            (60, 0.084, 0.079, 0.074),
            (75, 0.059, 0.054, 0.049),
        ],
        note="Perfil intermedio con leve-moderado deficit de fuerza (FVimb~69%).",
    ),
    "Halterofilo / fuerza (deficit velocidad)": dict(
        athlete="Halterofilo ejemplo",
        body_mass=95.0, hpo=0.40, alpha_deg=90.0,
        # Fo/kg=45, Sfv/kg=-22 -> Vo=2.05, Pmax/kg=23.0, FVimb~156% (deficit velocidad)
        trials=[
            (0,   0.317, 0.312, 0.307),
            (30,  0.246, 0.241, 0.236),
            (60,  0.192, 0.187, 0.182),
            (90,  0.149, 0.144, 0.139),
            (120, 0.114, 0.109, 0.104),
            (150, 0.086, 0.081, 0.076),
        ],
        note="Fo alta, Vo baja -> force-oriented. FVimb~156% (deficit de velocidad).",
    ),
    "Recreativo / sedentario": dict(
        athlete="Recreativo ejemplo",
        body_mass=70.0, hpo=0.36, alpha_deg=90.0,
        # Fo/kg=22, Sfv/kg=-11 -> Vo=2.00, Pmax/kg=11.0, FVimb~66% (deficit fuerza)
        trials=[
            (0,  0.128, 0.123, 0.118),
            (10, 0.100, 0.095, 0.090),
            (20, 0.076, 0.071, 0.066),
            (30, 0.056, 0.051, 0.046),
            (40, 0.040, 0.035, 0.030),
            (50, 0.026, 0.021, 0.016),
        ],
        note="Pmax/kg bajo (~11 W/kg). Suele mostrar deficit de fuerza relativo (FVimb~66%).",
    ),
}


# --------------------------------------------------------------------------- #
# GUI
# --------------------------------------------------------------------------- #

class FVPApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("FVP Jump Profile  -  Samozino method")
        self.geometry("1320x820")
        self.minsize(1180, 720)
        self.configure(bg=COL_BG)

        # Tema ttk
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=COL_BG, foreground="#111")
        style.configure("TFrame", background=COL_BG)
        style.configure("Card.TFrame", background=COL_CARD, relief="flat")
        style.configure("TLabel", background=COL_BG, foreground="#111")
        style.configure("Card.TLabel", background=COL_CARD)
        style.configure("Hint.TLabel", background=COL_CARD,
                        foreground=COL_MUTED, font=("Segoe UI", 8, "italic"))
        style.configure("Header.TLabel", background=COL_BG,
                        foreground="#111", font=("Segoe UI", 14, "bold"))
        style.configure("Sub.TLabel", background=COL_BG,
                        foreground=COL_MUTED, font=("Segoe UI", 9))
        style.configure("TLabelframe", background=COL_CARD,
                        foreground="#111", borderwidth=1, relief="solid")
        style.configure("TLabelframe.Label", background=COL_CARD,
                        foreground=COL_ACCENT, font=("Segoe UI", 10, "bold"))
        style.configure("TButton", padding=6, font=("Segoe UI", 9))
        style.configure("Accent.TButton", padding=8,
                        font=("Segoe UI", 10, "bold"))
        style.map("Accent.TButton",
                  background=[("!disabled", COL_ACCENT), ("active", "#1d4ed8")],
                  foreground=[("!disabled", "white")])
        style.configure("TNotebook", background=COL_BG, borderwidth=0)
        style.configure("TNotebook.Tab", padding=(16, 8),
                        font=("Segoe UI", 10, "bold"))
        style.map("TNotebook.Tab",
                  background=[("selected", COL_CARD), ("!selected", "#e5e7eb")],
                  foreground=[("selected", COL_ACCENT), ("!selected", "#374151")])
        style.configure("TEntry", fieldbackground="white")
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

        self.session = Session()
        self.last_result: Optional[FVPResult] = None
        self._validation_msgs: List[str] = []

        self._build_ui()
        self._refresh_table_from_session()
        self._validate_inputs()

    # ---- construccion de la UI ------------------------------------------ #
    def _build_ui(self) -> None:
        # Top bar
        top = ttk.Frame(self, padding=(10, 8))
        top.pack(side="top", fill="x")
        ttk.Label(top, text="FVP Jump Profile",
                  style="Header.TLabel").pack(side="left")
        ttk.Label(top, text="  metodo Samozino - Squat Jump con cargas",
                  style="Sub.TLabel").pack(side="left")

        bar = ttk.Frame(self, padding=(10, 0, 10, 6))
        bar.pack(side="top", fill="x")
        ttk.Button(bar, text="Nuevo", command=self.cmd_new).pack(side="left", padx=2)
        ttk.Button(bar, text="Cargar JSON", command=self.cmd_load).pack(side="left", padx=2)
        ttk.Button(bar, text="Guardar JSON", command=self.cmd_save).pack(side="left", padx=2)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)

        ttk.Label(bar, text="Arquetipo:", style="Sub.TLabel").pack(side="left", padx=(4, 4))
        self.var_archetype = tk.StringVar(value="")
        cb = ttk.Combobox(bar, textvariable=self.var_archetype,
                          values=list(ARCHETYPES.keys()),
                          state="readonly", width=36)
        cb.pack(side="left", padx=2)
        cb.bind("<<ComboboxSelected>>",
                lambda *_: self.cmd_load_archetype(self.var_archetype.get()))

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(bar, text="Calcular  >>",
                   style="Accent.TButton",
                   command=self.cmd_compute).pack(side="left", padx=4)
        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(bar, text="Exportar PDF",
                   command=self.cmd_export_pdf).pack(side="left", padx=2)
        ttk.Button(bar, text="Exportar Excel",
                   command=self.cmd_export_xlsx).pack(side="left", padx=2)

        # Notebook con pestanas
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        self.nb = nb

        self.tab_data = ttk.Frame(nb, style="TFrame")
        self.tab_results = ttk.Frame(nb, style="TFrame")
        self.tab_help = ttk.Frame(nb, style="TFrame")

        nb.add(self.tab_data, text=" 1. Datos ")
        nb.add(self.tab_results, text=" 2. Resultados ")
        nb.add(self.tab_help, text=" ? Ayuda ")

        self._build_tab_data(self.tab_data)
        self._build_tab_results(self.tab_results)
        self._build_tab_help(self.tab_help)

        # status bar
        self.var_status = tk.StringVar(value="Listo. Rellena los datos o carga un arquetipo de ejemplo.")
        status = ttk.Label(self, textvariable=self.var_status,
                           anchor="w", padding=(10, 4),
                           background="#1f2937", foreground="white")
        status.pack(side="bottom", fill="x")

    # ---- tab DATOS ------------------------------------------------------- #
    def _build_tab_data(self, parent: ttk.Frame) -> None:
        wrap = ttk.Frame(parent, padding=10)
        wrap.pack(fill="both", expand=True)

        # ---- atleta / sesion ----
        info = ttk.LabelFrame(wrap, text="Atleta / sesion", padding=12)
        info.pack(fill="x")

        self.var_athlete = tk.StringVar()
        self.var_date = tk.StringVar(value=self.session.date)
        self.var_bm = tk.StringVar(value="")
        self.var_hpo = tk.StringVar(value="")
        self.var_alpha = tk.StringVar(value="90")

        fields = [
            ("Atleta", self.var_athlete,
             "Nombre o codigo identificativo del atleta."),
            ("Fecha", self.var_date,
             "Fecha de la sesion (texto libre)."),
            ("Body mass (kg)", self.var_bm,
             f"Masa corporal del atleta. Rango plausible {RANGE_BM[0]:.0f}-{RANGE_BM[1]:.0f} kg."),
            ("Hpo - push-off (m)", self.var_hpo,
             f"Distancia de empuje vertical (trocanter en posicion baja a posicion de despegue extendido). "
             f"Tipico {RANGE_HPO[0]:.2f}-{RANGE_HPO[1]:.2f} m. Se mide UNA vez por atleta."),
            ("alpha (deg)", self.var_alpha,
             "Angulo de empuje. 90 = vertical puro (recomendado para SJ)."),
        ]
        self.lbl_status_field: dict = {}
        for r, (lbl, var, hint) in enumerate(fields):
            ttk.Label(info, text=lbl,
                      style="Card.TLabel",
                      font=("Segoe UI", 9, "bold")
                      ).grid(row=r, column=0, sticky="w", padx=(0, 8), pady=3)
            e = ttk.Entry(info, textvariable=var, width=20)
            e.grid(row=r, column=1, sticky="w", pady=3)
            ttk.Label(info, text=hint, style="Hint.TLabel",
                      wraplength=620, justify="left"
                      ).grid(row=r, column=2, sticky="w", padx=(10, 0), pady=3)
            var.trace_add("write", lambda *_: self._validate_inputs())

        info.columnconfigure(2, weight=1)

        # ---- tabla de ensayos ----
        tbl = ttk.LabelFrame(wrap,
                             text="Condiciones de carga  (al menos 2 validas; mejor 5-6)",
                             padding=12)
        tbl.pack(fill="both", expand=True, pady=(10, 0))

        ttk.Label(tbl,
                  text=("Introduce 3 saltos por condicion (en METROS). Se usa el mejor de los 3 como Hmax. "
                        "Salta los huecos si tienes menos condiciones. La masa adicional puede ser 0 (BW) "
                        "y suele crecer en pasos de 10-20 kg."),
                  style="Hint.TLabel", wraplength=1100, justify="left"
                  ).grid(row=0, column=0, columnspan=7, sticky="w", pady=(0, 8))

        headers = ["#", "Add. mass (kg)", "H1 (m)", "H2 (m)", "H3 (m)", "Hmax (m)", "Estado"]
        for c, h in enumerate(headers):
            ttk.Label(tbl, text=h, style="Card.TLabel",
                      font=("Segoe UI", 9, "bold")
                      ).grid(row=1, column=c, padx=4, pady=(0, 4), sticky="ew")

        self.entries: List[dict] = []
        for i in range(N_TRIALS):
            row = {}
            ttk.Label(tbl, text=str(i + 1), style="Card.TLabel",
                      font=("Segoe UI", 9, "bold")
                      ).grid(row=i + 2, column=0, padx=4, pady=2)
            for c, key in enumerate(["add_mass", "h1", "h2", "h3"], start=1):
                v = tk.StringVar()
                e = ttk.Entry(tbl, textvariable=v, width=12, justify="right")
                e.grid(row=i + 2, column=c, padx=4, pady=2, sticky="ew")
                v.trace_add("write", lambda *_, idx=i: (
                    self._update_hmax_label(idx), self._validate_inputs()))
                row[key] = v
            row["hmax_lbl"] = ttk.Label(tbl, text="-", width=10, anchor="e",
                                        style="Card.TLabel",
                                        font=("Consolas", 10, "bold"),
                                        foreground=COL_MUTED)
            row["hmax_lbl"].grid(row=i + 2, column=5, padx=4, pady=2, sticky="e")
            row["status_lbl"] = ttk.Label(tbl, text="-", style="Card.TLabel",
                                          foreground=COL_MUTED)
            row["status_lbl"].grid(row=i + 2, column=6, padx=8, pady=2, sticky="w")
            self.entries.append(row)

        for c in range(1, 6):
            tbl.columnconfigure(c, weight=1)
        tbl.columnconfigure(6, weight=2)

        # ---- panel de validacion ----
        self.val_frame = ttk.LabelFrame(wrap, text="Validacion", padding=10)
        self.val_frame.pack(fill="x", pady=(10, 0))
        self.val_text = tk.Text(self.val_frame, height=4, wrap="word",
                                font=("Segoe UI", 9), bd=0,
                                background=COL_CARD, foreground=COL_OK,
                                state="disabled")
        self.val_text.pack(fill="x")

    # ---- tab RESULTADOS -------------------------------------------------- #
    def _build_tab_results(self, parent: ttk.Frame) -> None:
        wrap = ttk.Frame(parent, padding=10)
        wrap.pack(fill="both", expand=True)

        # split horizontal
        pw = ttk.Panedwindow(wrap, orient="horizontal")
        pw.pack(fill="both", expand=True)

        left = ttk.Frame(pw, padding=(0, 0, 8, 0), width=420)
        right = ttk.Frame(pw)
        pw.add(left, weight=0)
        pw.add(right, weight=1)

        # KPI cards
        kpi = ttk.LabelFrame(left, text="Indicadores", padding=12)
        kpi.pack(fill="x")
        self.kpi_vars: dict = {}
        kpi_defs = [
            ("Fo (N)", "fo"),
            ("Vo (m/s)", "vo"),
            ("Pmax (W)", "pmax"),
            ("Pmax/kg (W/kg)", "pmax_kg"),
            ("Sfv (N.s/m/kg)", "sfv_kg"),
            ("Sfv opt (N.s/m/kg)", "sfv_opt"),
            ("FVimb (% del opt)", "fvimb"),
            ("r^2", "r2"),
        ]
        for r, (lbl, key) in enumerate(kpi_defs):
            ttk.Label(kpi, text=lbl, style="Card.TLabel"
                      ).grid(row=r, column=0, sticky="w", padx=4, pady=3)
            v = tk.StringVar(value="-")
            self.kpi_vars[key] = v
            ttk.Label(kpi, textvariable=v,
                      style="Card.TLabel",
                      font=("Consolas", 11, "bold"), foreground=COL_ACCENT
                      ).grid(row=r, column=1, sticky="e", padx=4, pady=3)
        kpi.columnconfigure(1, weight=1)

        reco_frame = ttk.LabelFrame(left, text="Recomendacion", padding=12)
        reco_frame.pack(fill="x", pady=(10, 0))
        self.var_reco = tk.StringVar(value="-")
        self.lbl_reco = ttk.Label(reco_frame, textvariable=self.var_reco,
                                  style="Card.TLabel",
                                  font=("Segoe UI", 11, "bold"),
                                  foreground=COL_ACCENT,
                                  wraplength=320, justify="left")
        self.lbl_reco.pack(fill="x")

        det = ttk.LabelFrame(left, text="Detalle", padding=8)
        det.pack(fill="both", expand=True, pady=(10, 0))
        det_inner = ttk.Frame(det)
        det_inner.pack(fill="both", expand=True)
        self.txt_res = tk.Text(det_inner, height=12, wrap="none",
                               font=("Consolas", 9),
                               bd=0, background=COL_CARD,
                               state="disabled")
        sb_y = ttk.Scrollbar(det_inner, orient="vertical",
                             command=self.txt_res.yview)
        sb_x = ttk.Scrollbar(det, orient="horizontal",
                             command=self.txt_res.xview)
        self.txt_res.configure(yscrollcommand=sb_y.set,
                               xscrollcommand=sb_x.set)
        self.txt_res.grid(row=0, column=0, sticky="nsew") if False else None
        # layout simple
        sb_y.pack(side="right", fill="y")
        self.txt_res.pack(side="left", fill="both", expand=True)
        sb_x.pack(side="bottom", fill="x")

        # graficos
        plots = ttk.LabelFrame(right, text="Perfiles F-v y P-v", padding=8)
        plots.pack(fill="both", expand=True)

        self.fig = Figure(figsize=(7.2, 6.4), dpi=100)
        self.ax_fv = self.fig.add_subplot(2, 1, 1)
        self.ax_pv = self.fig.add_subplot(2, 1, 2)
        self.fig.tight_layout(pad=3.0)

        self.canvas = FigureCanvasTkAgg(self.fig, master=plots)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        NavigationToolbar2Tk(self.canvas, plots).update()

        self._draw_empty_axes()

    # ---- tab AYUDA ------------------------------------------------------- #
    def _build_tab_help(self, parent: ttk.Frame) -> None:
        wrap = ttk.Frame(parent, padding=10)
        wrap.pack(fill="both", expand=True)

        txt = tk.Text(wrap, wrap="word", font=("Segoe UI", 10),
                      bd=0, background=COL_CARD, padx=16, pady=14)
        txt.pack(fill="both", expand=True)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")

        txt.tag_configure("h1", font=("Segoe UI", 14, "bold"),
                          foreground=COL_ACCENT, spacing3=8)
        txt.tag_configure("h2", font=("Segoe UI", 11, "bold"),
                          foreground="#111", spacing1=8, spacing3=4)
        txt.tag_configure("b", font=("Segoe UI", 10, "bold"))
        txt.tag_configure("mono", font=("Consolas", 10), foreground="#1e293b")
        txt.tag_configure("warn", foreground=COL_WARN, font=("Segoe UI", 10, "bold"))
        txt.tag_configure("ok", foreground=COL_OK, font=("Segoe UI", 10, "bold"))

        def w(text, *tags):
            txt.insert("end", text, tags)

        w("Como usar la aplicacion\n", "h1")
        w(
            "Esta herramienta calcula el perfil Fuerza-Velocidad (F-v) en salto vertical "
            "siguiendo el metodo de Samozino (Squat Jump con cargas crecientes). "
            "Sigue estos pasos:\n\n"
        )

        w("1. Pestana 'Datos' - Atleta / sesion\n", "h2")
        w("   - ", ); w("Body mass (kg)", "b")
        w(": masa corporal del atleta.\n")
        w("   - ", ); w("Hpo (m)", "b")
        w(": distancia de empuje vertical, medida UNA sola vez por atleta.\n")
        w("        Con cinta metrica: distancia entre el trocanter mayor en posicion baja\n"
          "        del SJ (rodilla ~90 grados) y el trocanter en extension completa de pie\n"
          "        con tobillo en flexion plantar maxima. Tipico: 0.30 - 0.45 m.\n")
        w("   - ", ); w("alpha (deg)", "b")
        w(": angulo de empuje. Deja 90 (vertical puro) salvo investigacion especifica.\n\n")

        w("2. Pestana 'Datos' - Condiciones de carga\n", "h2")
        w("   - Realiza el SJ con varias cargas (idealmente 5-6 condiciones).\n")
        w("   - Sugerencia: 0% BW, +20%, +40%, +60%, +80%, +100% BW como masa adicional.\n")
        w("   - Por cada condicion, 3 intentos. Se toma el ", )
        w("MEJOR", "b"); w(" como Hmax.\n")
        w("   - Las alturas se introducen en ", ); w("metros", "b")
        w(" (ej. 0.42, no 42 ni 30).\n")
        w("   - Si tienes plataforma de contactos, la altura es Hmax = g * tv^2 / 8\n"
          "     (calculada por la propia plataforma).\n\n")

        w("3. Pulsa 'Calcular  >>'\n", "h2")
        w("   La app ajusta una recta F = Fo + Sfv * V por minimos cuadrados y obtiene:\n")
        w("     Fo (N), Vo (m/s), Pmax = Fo*Vo/4, Sfv y la Sfv optima de Samozino 2012.\n")
        w("     FVimb = Sfv / Sfv_opt expresado en % del optimo.\n\n")

        w("4. Pestana 'Resultados'\n", "h2")
        w("   Veras los KPI, la grafica F-v con la recta de regresion y la recta optima\n"
          "   (verde), y el perfil P-v. La recomendacion sera:\n")
        w("     - Well balanced  ", "ok"); w("(±10% del optimo)\n")
        w("     - Deficit de FUERZA  ", "warn"); w("(FVimb < 90% del optimo)\n")
        w("     - Deficit de VELOCIDAD  ", "warn"); w("(FVimb > 110% del optimo)\n\n")

        w("5. Exportar\n", "h2")
        w("   - 'Exportar PDF': informe de 2 paginas con graficas y tabla.\n")
        w("   - 'Exportar Excel': hoja editable con datos y resultados.\n")
        w("   - 'Guardar JSON': para reabrir la sesion mas tarde.\n\n")

        w("Atajos / arquetipos\n", "h2")
        w("Usa el desplegable ", ); w("'Arquetipo'", "b")
        w(" en la barra superior para cargar ejemplos representativos:\n")
        for name, data in ARCHETYPES.items():
            w(f"   - {name}\n", "b")
            w(f"        {data['note']}\n")

        w("\nFormulas clave\n", "h2")
        w("    F = m_total * g * (Hmax / Hpo + 1)         (fuerza media en push-off)\n", "mono")
        w("    V = sqrt(g * Hmax / 2)                     (velocidad media del CoM)\n", "mono")
        w("    P = F * V                                  (potencia)\n", "mono")
        w("    Vo = -Fo / Sfv,  Pmax = Fo * Vo / 4\n", "mono")
        w("    Sfv_opt: Samozino et al. 2012 (depende de Pmax/kg, Hpo y alpha)\n\n", "mono")

        w("Errores comunes\n", "h2")
        w("   - Introducir Hmax en cm (ej. 30) en vez de metros (0.30). La app te avisa.\n")
        w("   - Olvidar Hpo (queda en 0) -> no calcula.\n")
        w("   - Menos de 2 condiciones validas -> no hay regresion.\n")
        w("   - r^2 < 0.95 -> los puntos no estan bien alineados; revisa la ejecucion.\n\n")

        w("Referencias\n", "h2")
        w("   Samozino et al. 2008, 2010, 2012, 2014, 2016 (ver enlaces en el Excel original).\n")

        txt.configure(state="disabled")

    # ---- helpers --------------------------------------------------------- #
    def _draw_empty_axes(self) -> None:
        for ax, title, xl, yl in [
            (self.ax_fv, "F-v profile", "Velocity (m/s)", "Force (N)"),
            (self.ax_pv, "P-v profile", "Velocity (m/s)", "Power (W)"),
        ]:
            ax.clear()
            ax.set_title(title)
            ax.set_xlabel(xl)
            ax.set_ylabel(yl)
            ax.grid(True, alpha=0.3)
            ax.text(0.5, 0.5,
                    "Rellena los datos en la pestana 'Datos'\ny pulsa 'Calcular'",
                    transform=ax.transAxes, ha="center", va="center",
                    color=COL_MUTED, fontsize=10, style="italic")
        self.canvas.draw_idle()

    @staticmethod
    def _parse_float(txt: str) -> Optional[float]:
        txt = (txt or "").strip().replace(",", ".")
        if not txt:
            return None
        try:
            return float(txt)
        except ValueError:
            return None

    def _update_hmax_label(self, idx: int) -> None:
        row = self.entries[idx]
        vals = []
        for k in ("h1", "h2", "h3"):
            v = self._parse_float(row[k].get())
            if v is not None and v > 0:
                vals.append(v)
        if vals:
            best = max(vals)
            row["hmax_lbl"].configure(text=f"{best:.3f}",
                                      foreground=COL_ACCENT)
        else:
            row["hmax_lbl"].configure(text="-", foreground=COL_MUTED)

    def _read_session_from_ui(self) -> None:
        s = self.session
        s.athlete = self.var_athlete.get().strip()
        s.date = self.var_date.get().strip() or datetime.now().strftime("%Y-%m-%d %H:%M")
        s.body_mass = self._parse_float(self.var_bm.get()) or 0.0
        s.hpo = self._parse_float(self.var_hpo.get()) or 0.0
        s.alpha_deg = self._parse_float(self.var_alpha.get()) or 90.0

        s.trials = []
        for row in self.entries:
            s.trials.append(Trial(
                add_mass=self._parse_float(row["add_mass"].get()) or 0.0,
                h1=self._parse_float(row["h1"].get()),
                h2=self._parse_float(row["h2"].get()),
                h3=self._parse_float(row["h3"].get()),
            ))

    def _refresh_table_from_session(self) -> None:
        s = self.session
        self.var_athlete.set(s.athlete)
        self.var_date.set(s.date)
        self.var_bm.set("" if s.body_mass <= 0 else f"{s.body_mass:g}")
        self.var_hpo.set("" if s.hpo <= 0 else f"{s.hpo:g}")
        self.var_alpha.set(f"{s.alpha_deg:g}")
        for i, row in enumerate(self.entries):
            t = s.trials[i] if i < len(s.trials) else Trial()
            row["add_mass"].set("" if not t.add_mass else f"{t.add_mass:g}")
            row["h1"].set("" if t.h1 is None else f"{t.h1:g}")
            row["h2"].set("" if t.h2 is None else f"{t.h2:g}")
            row["h3"].set("" if t.h3 is None else f"{t.h3:g}")
            self._update_hmax_label(i)
        self._validate_inputs()

    def _set_results_text(self, txt: str) -> None:
        self.txt_res.configure(state="normal")
        self.txt_res.delete("1.0", "end")
        self.txt_res.insert("1.0", txt)
        self.txt_res.configure(state="disabled")

    def _set_validation_text(self, lines: List[Tuple[str, str]]) -> None:
        """lines = [(level, msg)] level in {ok, warn, err}."""
        self.val_text.configure(state="normal")
        self.val_text.delete("1.0", "end")
        if not lines:
            self.val_text.insert("end", "OK - datos validos. Pulsa 'Calcular'.\n")
            self.val_text.configure(foreground=COL_OK)
        else:
            color = COL_OK
            for lvl, msg in lines:
                self.val_text.insert("end", f"  - {msg}\n")
                if lvl == "err":
                    color = COL_WARN
                elif lvl == "warn" and color != COL_WARN:
                    color = "#b45309"
            self.val_text.configure(foreground=color)
        self.val_text.configure(state="disabled")

    def _validate_inputs(self) -> bool:
        """Recorre la UI y muestra mensajes de validacion. Devuelve True si todo OK."""
        msgs: List[Tuple[str, str]] = []

        bm = self._parse_float(self.var_bm.get())
        hpo = self._parse_float(self.var_hpo.get())
        alpha = self._parse_float(self.var_alpha.get())

        if bm is None or bm <= 0:
            msgs.append(("err", "Falta Body mass (kg)."))
        elif not (RANGE_BM[0] <= bm <= RANGE_BM[1]):
            msgs.append(("warn",
                f"Body mass = {bm:g} kg fuera del rango plausible "
                f"({RANGE_BM[0]:.0f}-{RANGE_BM[1]:.0f})."))

        if hpo is None or hpo <= 0:
            msgs.append(("err", "Falta Hpo (m). Mide la distancia de empuje (ver Ayuda)."))
        elif not (RANGE_HPO[0] <= hpo <= RANGE_HPO[1]):
            msgs.append(("warn",
                f"Hpo = {hpo:g} m fuera del rango plausible "
                f"({RANGE_HPO[0]:.2f}-{RANGE_HPO[1]:.2f}). Confirma que es METROS."))

        if alpha is None or not (RANGE_ALPHA[0] <= alpha <= RANGE_ALPHA[1]):
            msgs.append(("warn",
                f"alpha = {alpha} fuera del rango {RANGE_ALPHA[0]:.0f}-{RANGE_ALPHA[1]:.0f} deg."))

        # filas
        valid_rows = 0
        for i, row in enumerate(self.entries, 1):
            hs = [self._parse_float(row[k].get()) for k in ("h1", "h2", "h3")]
            hs_ok = [h for h in hs if h is not None and h > 0]
            add = self._parse_float(row["add_mass"].get())

            row_status = "-"
            row_color = COL_MUTED
            if not hs_ok and (add is None or add == 0):
                pass  # vacia
            else:
                if not hs_ok:
                    row_status = "Falta altura"
                    row_color = COL_WARN
                    msgs.append(("err", f"Fila {i}: hay masa pero ninguna altura valida."))
                else:
                    h = max(hs_ok)
                    if h > 5:  # casi seguro cm
                        row_status = "cm? usa metros"
                        row_color = COL_WARN
                        msgs.append(("err",
                            f"Fila {i}: Hmax = {h:g} parece estar en cm. "
                            f"Usa metros (ej. 0.{int(h):02d})."))
                    elif not (RANGE_HMAX[0] <= h <= RANGE_HMAX[1]):
                        row_status = f"Hmax fuera de rango"
                        row_color = "#b45309"
                        msgs.append(("warn",
                            f"Fila {i}: Hmax = {h:.3f} m fuera de "
                            f"{RANGE_HMAX[0]:.2f}-{RANGE_HMAX[1]:.2f} m."))
                    else:
                        row_status = "OK"
                        row_color = COL_OK
                        valid_rows += 1
                    # CV intra-condicion
                    if len(hs_ok) >= 2:
                        m = sum(hs_ok) / len(hs_ok)
                        sd = (sum((x - m) ** 2 for x in hs_ok) / len(hs_ok)) ** 0.5
                        cv = sd / m * 100 if m > 0 else 0
                        if cv > 5:
                            msgs.append(("warn",
                                f"Fila {i}: CV entre intentos = {cv:.1f}% (>5%). "
                                f"Revisa la ejecucion."))
            row["status_lbl"].configure(text=row_status, foreground=row_color)

        if valid_rows < 2:
            msgs.append(("err",
                f"Necesitas al menos 2 condiciones validas para regresion (tienes {valid_rows})."))
        elif valid_rows < 4:
            msgs.append(("warn",
                f"Solo {valid_rows} condiciones validas. Recomendado 5-6 para fiabilidad."))

        self._set_validation_text(msgs)
        all_ok = not any(lvl == "err" for lvl, _ in msgs)
        self.var_status.set("Datos validos. Pulsa 'Calcular'." if all_ok
                            else "Hay problemas en los datos. Revisa la pestana 'Datos'.")
        return all_ok

    # ---- comandos -------------------------------------------------------- #
    def cmd_new(self) -> None:
        if not messagebox.askyesno("Nuevo", "Descartar datos actuales?"):
            return
        self.session = Session()
        self.last_result = None
        self.var_archetype.set("")
        self._refresh_table_from_session()
        self._reset_results()
        self.nb.select(self.tab_data)

    def cmd_load_archetype(self, name: str) -> None:
        data = ARCHETYPES.get(name)
        if not data:
            return
        self.session = Session(
            athlete=data["athlete"],
            body_mass=data["body_mass"],
            hpo=data["hpo"],
            alpha_deg=data["alpha_deg"],
            trials=[Trial(add_mass=m, h1=h1, h2=h2, h3=h3)
                    for (m, h1, h2, h3) in data["trials"]],
        )
        while len(self.session.trials) < N_TRIALS:
            self.session.trials.append(Trial())
        self.last_result = None
        self._refresh_table_from_session()
        self._reset_results()
        self.var_status.set(f"Arquetipo cargado: {name}.  Pulsa 'Calcular' para ver resultados.")

    def _reset_results(self) -> None:
        for k in self.kpi_vars:
            self.kpi_vars[k].set("-")
        self.var_reco.set("-")
        self.lbl_reco.configure(foreground=COL_MUTED)
        self._set_results_text("")
        self._draw_empty_axes()

    def cmd_load(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.session = Session(
                athlete=data.get("athlete", ""),
                date=data.get("date", ""),
                body_mass=float(data.get("body_mass", 0)),
                hpo=float(data.get("hpo", 0)),
                alpha_deg=float(data.get("alpha_deg", 90)),
                trials=[Trial(**t) for t in data.get("trials", [])],
            )
            while len(self.session.trials) < N_TRIALS:
                self.session.trials.append(Trial())
            self._refresh_table_from_session()
            self._reset_results()
        except Exception as e:
            messagebox.showerror("Error al cargar", str(e))

    def cmd_save(self) -> None:
        self._read_session_from_ui()
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile=f"FVP_{self._safe_name()}.json",
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(asdict(self.session), f, indent=2, ensure_ascii=False)
            messagebox.showinfo("Guardado", f"Sesion guardada en:\n{path}")
        except Exception as e:
            messagebox.showerror("Error al guardar", str(e))

    def cmd_compute(self) -> None:
        self._read_session_from_ui()
        if not self._validate_inputs():
            messagebox.showwarning(
                "Datos invalidos",
                "Hay problemas en los datos. Revisa el panel de validacion "
                "en la pestana 'Datos'.")
            self.nb.select(self.tab_data)
            return
        try:
            res = self.session.compute()
        except Exception as e:
            messagebox.showerror("Error de calculo", str(e))
            return
        self.last_result = res
        self._render_results(res)
        self._render_plots(res)
        self.nb.select(self.tab_results)
        self.var_status.set(
            f"Calculo OK: r²={res.r2:.3f}, FVimb={res.FVimb_ratio*100:.1f}% del optimo "
            f"-> {res.recommendation}")

    def cmd_export_pdf(self) -> None:
        if not self._ensure_result():
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            filetypes=[("PDF", "*.pdf")],
            initialfile=f"FVP_{self._safe_name()}.pdf",
        )
        if not path:
            return
        try:
            self._export_pdf(path)
            messagebox.showinfo("PDF", f"Informe guardado en:\n{path}")
        except Exception as e:
            messagebox.showerror("Error PDF", str(e))

    def cmd_export_xlsx(self) -> None:
        if not self._ensure_result():
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
            initialfile=f"FVP_{self._safe_name()}.xlsx",
        )
        if not path:
            return
        try:
            self._export_xlsx(path)
            messagebox.showinfo("Excel", f"Informe guardado en:\n{path}")
        except Exception as e:
            messagebox.showerror("Error Excel", str(e))

    # ---- render ---------------------------------------------------------- #
    def _render_results(self, r: FVPResult) -> None:
        s = self.session
        self.kpi_vars["fo"].set(f"{r.Fo:>8.1f}   ({r.Fo_kg:.2f}/kg)")
        self.kpi_vars["vo"].set(f"{r.Vo:>8.2f}")
        self.kpi_vars["pmax"].set(f"{r.Pmax:>8.0f}")
        self.kpi_vars["pmax_kg"].set(f"{r.Pmax_kg:>8.2f}")
        self.kpi_vars["sfv_kg"].set(f"{r.Sfv_kg:>8.3f}")
        self.kpi_vars["sfv_opt"].set(f"{r.Sfv_opt_kg:>8.3f}")
        self.kpi_vars["fvimb"].set(f"{r.FVimb_ratio*100:>7.1f} %")
        self.kpi_vars["r2"].set(f"{r.r2:>8.3f}")

        if "balanced" in r.recommendation.lower():
            self.lbl_reco.configure(foreground=COL_OK)
        elif "FUERZA" in r.recommendation:
            self.lbl_reco.configure(foreground=COL_WARN)
        elif "VELOCIDAD" in r.recommendation:
            self.lbl_reco.configure(foreground="#b45309")
        else:
            self.lbl_reco.configure(foreground=COL_ACCENT)
        self.var_reco.set(
            f"{r.recommendation}\n\n"
            f"FVimb = {r.FVimb_ratio*100:.1f} %  ({r.FVimb_pct:.1f} % de desbalance)"
        )

        lines = [
            f"Atleta : {s.athlete or '-'}",
            f"Fecha  : {s.date}",
            f"BM  = {s.body_mass:.1f} kg",
            f"Hpo = {s.hpo:.3f} m   alpha = {s.alpha_deg:.0f} deg",
            f"N validos = {len(r.F)}    r^2 = {r.r2:.3f}",
            "-" * 38,
            f"Fo   = {r.Fo:7.1f} N   ({r.Fo_kg:5.2f} N/kg)",
            f"Vo   = {r.Vo:7.2f} m/s",
            f"Sfv  = {r.Sfv:7.2f} N.s/m",
            f"     = {r.Sfv_kg:7.3f} N.s/m/kg",
            f"Pmax = {r.Pmax:7.1f} W   ({r.Pmax_kg:5.2f} W/kg)",
            "-" * 38,
            f"Sfv opt = {r.Sfv_opt_kg:7.3f} N.s/m/kg",
            f"FVimb   = {r.FVimb_ratio*100:6.1f} % del optimo",
            f"Desbal. = {r.FVimb_pct:6.1f} %",
        ]
        self._set_results_text("\n".join(lines))

    def _render_plots(self, r: FVPResult) -> None:
        s = self.session

        # --- F-v ---
        ax = self.ax_fv
        ax.clear()

        # zona +/-10% del optimo (banda)
        sfv_opt = r.Sfv_opt_kg * s.body_mass if not math.isnan(r.Sfv_opt_kg) else None
        Fo_opt = Vo_opt = None
        if sfv_opt is not None:
            try:
                Fo_opt = math.sqrt(-4 * r.Pmax * sfv_opt)
                Vo_opt = -Fo_opt / sfv_opt
            except ValueError:
                Fo_opt = Vo_opt = None

        v_max = max(r.Vo, r.V.max(), Vo_opt or 0) * 1.10
        f_max = max(r.Fo, r.F.max(), Fo_opt or 0) * 1.10
        v_line = np.linspace(0, v_max, 200)

        # banda optima +/-10%
        if Fo_opt is not None:
            for k_lo, k_hi, alpha_band in [(0.9, 1.1, 0.10)]:
                f1 = sfv_opt * v_line + Fo_opt * k_lo  # menor pendiente abs
                f2 = sfv_opt * v_line + Fo_opt * k_hi
                ax.fill_between(v_line, np.clip(f1, 0, None), np.clip(f2, 0, None),
                                color=COL_OPT, alpha=alpha_band,
                                label="Zona ±10% del optimo")

        # mediciones
        ax.scatter(r.V, r.F, color=COL_MEAS, s=55, zorder=4,
                   edgecolor="white", linewidth=1.2, label="Mediciones")

        # regresion
        ax.plot(v_line, r.Sfv * v_line + r.Fo, "-", color=COL_FIT, lw=2,
                label=f"Regresion (r²={r.r2:.3f})")

        # recta optima
        if Fo_opt is not None:
            v_opt = np.linspace(0, Vo_opt * 1.05, 100)
            ax.plot(v_opt, sfv_opt * v_opt + Fo_opt, "--", color=COL_OPT, lw=2,
                    label="F-v optimo (mismo Pmax)")

        # marcadores Fo y Vo
        ax.axhline(r.Fo, color=COL_FIT, ls=":", lw=0.8, alpha=0.5)
        ax.axvline(r.Vo, color=COL_FIT, ls=":", lw=0.8, alpha=0.5)
        ax.annotate(f"Fo={r.Fo:.0f} N", (0, r.Fo), xytext=(5, 5),
                    textcoords="offset points", fontsize=8, color=COL_FIT)
        ax.annotate(f"Vo={r.Vo:.2f}", (r.Vo, 0), xytext=(5, 5),
                    textcoords="offset points", fontsize=8, color=COL_FIT)

        ax.set_title(f"F-v profile  -  FVimb = {r.FVimb_ratio*100:.1f}% del optimo  ({r.recommendation})")
        ax.set_xlabel("Velocity (m/s)")
        ax.set_ylabel("Force (N)")
        ax.legend(loc="upper right", fontsize=8)
        ax.set_xlim(0, v_max)
        ax.set_ylim(0, f_max)

        # --- P-v ---
        ax = self.ax_pv
        ax.clear()
        v_line = np.linspace(0.001, r.Vo * 1.05, 300)
        p_curve = v_line * (r.Sfv * v_line + r.Fo)
        ax.fill_between(v_line, 0, np.clip(p_curve, 0, None),
                        color=COL_POWER, alpha=0.12)
        ax.plot(v_line, p_curve, "-", color=COL_POWER, lw=2,
                label=f"Pmax = {r.Pmax:.0f} W ({r.Pmax_kg:.1f} W/kg)")
        ax.scatter(r.V, r.P, color=COL_POWER, s=55, zorder=4,
                   edgecolor="white", linewidth=1.2, label="Mediciones")
        ax.axhline(r.Pmax, color="#888", ls=":", lw=1)
        # velocidad de potencia maxima (Vo/2)
        ax.axvline(r.Vo / 2, color="#888", ls=":", lw=1)
        ax.annotate(f"V@Pmax = {r.Vo/2:.2f}", (r.Vo / 2, r.Pmax * 0.05),
                    xytext=(5, 0), textcoords="offset points",
                    fontsize=8, color="#555")
        ax.set_title("P-v profile")
        ax.set_xlabel("Velocity (m/s)")
        ax.set_ylabel("Power (W)")
        ax.legend(loc="lower center", fontsize=8)
        ax.set_xlim(0, r.Vo * 1.10)
        ax.set_ylim(0, r.Pmax * 1.20)

        self.fig.tight_layout(pad=2.5)
        self.canvas.draw_idle()

    # ---- exports --------------------------------------------------------- #
    def _ensure_result(self) -> bool:
        if self.last_result is None:
            messagebox.showwarning("Falta calculo", "Primero pulsa 'Calcular'.")
            return False
        return True

    def _safe_name(self) -> str:
        name = (self.session.athlete or "session").strip().replace(" ", "_")
        return "".join(c for c in name if c.isalnum() or c in "_-") or "session"

    def _export_pdf(self, path: str) -> None:
        r = self.last_result
        s = self.session
        with PdfPages(path) as pdf:
            # Pagina 1: figuras
            fig = Figure(figsize=(8.27, 11.69), dpi=120)  # A4
            fig.suptitle(f"FVP Jump Profile  -  {s.athlete or '-'}  ({s.date})",
                         fontsize=12, fontweight="bold")
            ax1 = fig.add_subplot(2, 1, 1)
            ax2 = fig.add_subplot(2, 1, 2)

            # F-v
            ax1.scatter(r.V, r.F, color="#1f77b4", zorder=3)
            v_line = np.linspace(0, max(r.Vo, r.V.max()) * 1.05, 100)
            ax1.plot(v_line, r.Sfv * v_line + r.Fo, color="#1f77b4",
                     label=f"r²={r.r2:.3f}")
            if not math.isnan(r.Sfv_opt_kg):
                sfv_opt = r.Sfv_opt_kg * s.body_mass
                try:
                    Fo_opt = math.sqrt(-4 * r.Pmax * sfv_opt)
                    v_opt = np.linspace(0, -Fo_opt / sfv_opt * 1.05, 100)
                    ax1.plot(v_opt, sfv_opt * v_opt + Fo_opt, "--", color="#2ca02c",
                             label="F-v optimo")
                except ValueError:
                    pass
            ax1.set_title(f"F-v  -  FVimb {r.FVimb_ratio*100:.1f}%  ({r.recommendation})")
            ax1.set_xlabel("V (m/s)"); ax1.set_ylabel("F (N)")
            ax1.grid(True, alpha=0.3); ax1.legend(fontsize=8)
            ax1.set_xlim(left=0); ax1.set_ylim(bottom=0)

            # P-v
            ax2.scatter(r.V, r.P, color="#d62728", zorder=3)
            v_line = np.linspace(0.01, r.Vo * 1.05, 200)
            ax2.plot(v_line, v_line * (r.Sfv * v_line + r.Fo), color="#d62728",
                     label=f"Pmax={r.Pmax:.0f} W")
            ax2.axhline(r.Pmax, color="#888", ls=":", lw=1)
            ax2.set_title("P-v")
            ax2.set_xlabel("V (m/s)"); ax2.set_ylabel("P (W)")
            ax2.grid(True, alpha=0.3); ax2.legend(fontsize=8)
            ax2.set_xlim(left=0); ax2.set_ylim(bottom=0)

            fig.tight_layout(rect=[0, 0, 1, 0.96])
            pdf.savefig(fig)

            # Pagina 2: tabla resumen
            fig2 = Figure(figsize=(8.27, 11.69), dpi=120)
            fig2.suptitle("Datos y resultados", fontsize=12, fontweight="bold")
            ax = fig2.add_subplot(1, 1, 1)
            ax.axis("off")
            txt = (
                f"Atleta: {s.athlete or '-'}\n"
                f"Fecha: {s.date}\n"
                f"Body mass: {s.body_mass:.1f} kg     Hpo: {s.hpo:.3f} m     "
                f"alpha: {s.alpha_deg:.0f} deg\n\n"
                f"Fo      = {r.Fo:8.1f} N        ({r.Fo_kg:6.2f} N/kg)\n"
                f"Vo      = {r.Vo:8.2f} m/s\n"
                f"Sfv     = {r.Sfv:8.2f} N.s/m    ({r.Sfv_kg:6.3f} /kg)\n"
                f"Pmax    = {r.Pmax:8.1f} W        ({r.Pmax_kg:6.2f} W/kg)\n"
                f"Sfv opt = {r.Sfv_opt_kg:8.3f} N.s/m/kg\n"
                f"FVimb   = {r.FVimb_ratio*100:6.1f} % del optimo  "
                f"({r.FVimb_pct:5.1f} % desbalance)\n"
                f"r²      = {r.r2:.3f}\n\n"
                f"Recomendacion: {r.recommendation}\n"
            )
            ax.text(0.02, 0.98, txt, family="monospace", va="top", fontsize=10)

            # tabla de ensayos
            cell_text = [["#", "Add (kg)", "H1", "H2", "H3", "Hmax", "F (N)", "V (m/s)", "P (W)"]]
            j = 0
            for i, t in enumerate(s.trials, 1):
                h = t.hmax
                if h is None:
                    cell_text.append([str(i), f"{t.add_mass:g}",
                                      _f(t.h1), _f(t.h2), _f(t.h3), "-", "-", "-", "-"])
                else:
                    cell_text.append([str(i), f"{t.add_mass:g}",
                                      _f(t.h1), _f(t.h2), _f(t.h3), f"{h:.3f}",
                                      f"{r.F[j]:.0f}", f"{r.V[j]:.2f}", f"{r.P[j]:.0f}"])
                    j += 1
            ax.table(cellText=cell_text, loc="lower center", cellLoc="center",
                     colWidths=[0.05, 0.10, 0.09, 0.09, 0.09, 0.10, 0.10, 0.10, 0.10])
            pdf.savefig(fig2)

    def _export_xlsx(self, path: str) -> None:
        from openpyxl import Workbook
        from openpyxl.styles import Font, Alignment, PatternFill

        r = self.last_result
        s = self.session
        wb = Workbook()
        ws = wb.active
        ws.title = "FVP"

        bold = Font(bold=True)
        head_fill = PatternFill("solid", fgColor="DDDDDD")

        ws["A1"] = "FVP Jump Profile"
        ws["A1"].font = Font(bold=True, size=14)
        ws["A3"] = "Atleta"; ws["B3"] = s.athlete
        ws["A4"] = "Fecha"; ws["B4"] = s.date
        ws["A5"] = "Body mass (kg)"; ws["B5"] = s.body_mass
        ws["A6"] = "Hpo (m)"; ws["B6"] = s.hpo
        ws["A7"] = "alpha (deg)"; ws["B7"] = s.alpha_deg
        for c in ("A3", "A4", "A5", "A6", "A7"):
            ws[c].font = bold

        headers = ["#", "Add. mass (kg)", "H1 (m)", "H2 (m)", "H3 (m)",
                   "Hmax (m)", "F (N)", "V (m/s)", "P (W)"]
        for c, h in enumerate(headers, 1):
            cell = ws.cell(row=9, column=c, value=h)
            cell.font = bold
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center")

        j = 0
        for i, t in enumerate(s.trials, 1):
            row = 9 + i
            ws.cell(row=row, column=1, value=i)
            ws.cell(row=row, column=2, value=t.add_mass)
            ws.cell(row=row, column=3, value=t.h1)
            ws.cell(row=row, column=4, value=t.h2)
            ws.cell(row=row, column=5, value=t.h3)
            h = t.hmax
            if h is not None:
                ws.cell(row=row, column=6, value=h)
                ws.cell(row=row, column=7, value=float(r.F[j]))
                ws.cell(row=row, column=8, value=float(r.V[j]))
                ws.cell(row=row, column=9, value=float(r.P[j]))
                j += 1

        # resultados
        out_row = 9 + N_TRIALS + 2
        items = [
            ("Fo (N)", r.Fo), ("Fo (N/kg)", r.Fo_kg),
            ("Vo (m/s)", r.Vo),
            ("Sfv (N.s/m)", r.Sfv), ("Sfv (N.s/m/kg)", r.Sfv_kg),
            ("Pmax (W)", r.Pmax), ("Pmax (W/kg)", r.Pmax_kg),
            ("Sfv opt (N.s/m/kg)", r.Sfv_opt_kg),
            ("FVimb (% del optimo)", r.FVimb_ratio * 100),
            ("Desbalance (%)", r.FVimb_pct),
            ("r^2", r.r2),
            ("Recomendacion", r.recommendation),
        ]
        for i, (k, v) in enumerate(items):
            ws.cell(row=out_row + i, column=1, value=k).font = bold
            ws.cell(row=out_row + i, column=2, value=v)

        for col, w in zip("ABCDEFGHI", [16, 14, 10, 10, 10, 10, 10, 10, 10]):
            ws.column_dimensions[col].width = w

        wb.save(path)


def _f(x: Optional[float]) -> str:
    return "" if x is None else f"{x:.3f}"


# --------------------------------------------------------------------------- #
def main() -> None:
    app = FVPApp()
    app.mainloop()


if __name__ == "__main__":
    main()
