import math
import json
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

try:
    import numpy as np
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
except ImportError:
    messagebox.showerror("缺少套件", "請先在終端機執行: pip install numpy matplotlib")
    exit()

# ==========================================
# 核心計算邏輯
# ==========================================
def get_params():
    params = {}
    for key, entry in entries.items():
        val_str = entry.get().strip()
        if not val_str:
            raise ValueError(f"欄位 [{labels_text[key]}] 不可為空！")
        params[key] = float(val_str)
    
    # 基礎防呆
    p = params
    if p['ds'] <= 0 or p['dh'] <= 0 or p['do'] <= 0 or p['L'] <= 0: raise ValueError("幾何尺寸必須大於 0")
    if p['do'] <= p['dh']: raise ValueError("孔的外徑必須大於內徑")
    if p['di'] >= p['ds']: raise ValueError("軸的內徑必須小於外徑")
    if p['s_up'] < p['s_low'] or p['h_up'] < p['h_low']: raise ValueError("公差上限不能小於下限")
    if p['rpm'] < 0: raise ValueError("轉速不能為負數")
    return p

def calculate_fit():
    try:
        p = get_params()
        d_calc = (p['ds'] + p['dh']) / 2

        # 靜態過盈量
        delta_stat_max = (p['ds'] + p['s_up']) - (p['dh'] + p['h_low'])
        delta_stat_min = (p['ds'] + p['s_low']) - (p['dh'] + p['h_up'])
        if delta_stat_max <= 0: raise ValueError("計算結果無過盈量 (間隙配合)")

        # 力學計算核心 (回傳 P, F_kN, T_Nm, sig_h, sig_s)
        def calc_mech(delta_val):
            if delta_val <= 0: return 0, 0, 0, 0, 0 
            hub_term = (1 / p['Eh']) * (((p['do']**2 + d_calc**2) / (p['do']**2 - d_calc**2)) + p['vh'])
            shaft_term = (1 / p['Es']) * ((1 - p['vs']) if p['di'] == 0 else (((d_calc**2 + p['di']**2) / (d_calc**2 - p['di']**2)) - p['vs']))
            P = delta_val / (d_calc * (hub_term + shaft_term))
            F_kN = (P * (math.pi * d_calc * p['L']) * p['mu']) / 1000
            T_Nm = (F_kN * 1000 * (d_calc / 2)) / 1000
            sig_h = P * ((p['do']**2 + d_calc**2) / (p['do']**2 - d_calc**2))
            sig_s = -P if p['di'] == 0 else -P * (2 * d_calc**2) / (d_calc**2 - p['di']**2)
            return P, F_kN, T_Nm, sig_h, sig_s

        # === 靜態結果 ===
        stat_P_max, stat_F_max, stat_T_max, stat_sigh, stat_sigs = calc_mech(delta_stat_max)
        
        # === 純熱套建議溫度 ===
        req_exp = delta_stat_max + p['clearance']
        temp_hub_pure = p['Ta'] + (req_exp / (d_calc * p['alpha_h'] * 1e-6))
        temp_shaft_pure = p['Ta'] - (req_exp / (d_calc * p['alpha_s'] * 1e-6))

        # === 混合工法 (加熱/冷卻+壓入) ===
        # 計算組裝當下(熱脹冷縮後)的實際過盈量
        delta_assy_max = delta_stat_max + d_calc * (p['alpha_s']*1e-6 * (p['T_shaft_assy'] - p['Ta']) - p['alpha_h']*1e-6 * (p['T_hub_assy'] - p['Ta']))
        _, assy_F_max, _, _, _ = calc_mech(delta_assy_max)

        # === 動態運轉 ===
        thermal_chg = d_calc * (p['To'] - p['Ta']) * (p['alpha_s']*1e-6 - p['alpha_h']*1e-6)
        
        omega = 2 * math.pi * p['rpm'] / 60
        R_c, R_ho, R_si = (d_calc/2)/1000, (p['do']/2)/1000, (p['di']/2)/1000
        dR_h_m = (p['rho_h'] * omega**2 * R_c / (4 * p['Eh']*1e6)) * ((3+p['vh'])*R_ho**2 + (1-p['vh'])*R_c**2) if p['rpm']>0 else 0
        dR_s_m = 0
        if p['rpm']>0:
            dR_s_m = (p['rho_s'] * omega**2 * R_c / (4 * p['Es']*1e6)) * ((1-p['vs'])*R_c**2 if p['di']==0 else (3+p['vs'])*R_si**2 + (1-p['vs'])*R_c**2)
        centrifugal_chg = (dR_s_m - dR_h_m) * 2 * 1000

        delta_dyn_min = delta_stat_min + thermal_chg + centrifugal_chg
        dyn_P_min, dyn_F_min, dyn_T_min, _, _ = calc_mech(delta_dyn_min)

        # === 更新 UI ===
        # 靜態區
        var_stat_max.set(f"{delta_stat_max:.4f} mm")
        var_stat_P.set(f"{stat_P_max:.2f} MPa")
        var_stat_sigh.set(f"{stat_sigh:.2f} MPa (拉應力)")
        var_stat_sigs.set(f"{stat_sigs:.2f} MPa (壓應力)")
        var_stat_F.set(f"{stat_F_max:.2f} kN")
        
        # 組裝區
        var_pure_hub.set(f"{temp_hub_pure:.1f} °C")
        var_pure_shaft.set(f"{temp_shaft_pure:.1f} °C")
        var_assy_F.set(f"{assy_F_max:.2f} kN" if delta_assy_max > 0 else "0.00 kN (已產生間隙，可順利推入)")

        # 動態區
        var_dyn_comp.set(f"熱: {thermal_chg:+.4f} / 離心: {centrifugal_chg:+.4f} mm")
        if delta_dyn_min <= 0:
            var_dyn_min.set("!!! 動態脫離 (失效) !!!")
            var_dyn_Tmin.set("0.00 N-m (打滑)")
            var_dyn_Tmin_label.config(foreground="red")
        else:
            var_dyn_min.set(f"{delta_dyn_min:.4f} mm")
            var_dyn_Tmin.set(f"{dyn_T_min:.2f} N-m")
            var_dyn_Tmin_label.config(foreground="#0052cc")

    except Exception as e:
        messagebox.showerror("錯誤", str(e))

# ==========================================
# 繪製動態失效邊界圖
# ==========================================
def plot_failure_map():
    try:
        p = get_params()
        d_calc = (p['ds'] + p['dh']) / 2
        delta_stat_min = (p['ds'] + p['s_low']) - (p['dh'] + p['h_up'])

        # 設定圖表網格範圍 (溫度: 室溫 ~ 運轉溫度*1.5 或 +100度, 轉速: 0 ~ RPM*1.5)
        max_T = max(p['To'] * 1.5, p['Ta'] + 100)
        max_RPM = max(p['rpm'] * 1.5, 5000)
        
        T_vals = np.linspace(p['Ta'], max_T, 100)
        RPM_vals = np.linspace(0, max_RPM, 100)
        T_grid, RPM_grid = np.meshgrid(T_vals, RPM_vals)

        # 向量化計算熱膨脹
        thermal_grid = d_calc * (T_grid - p['Ta']) * (p['alpha_s']*1e-6 - p['alpha_h']*1e-6)

        # 向量化計算離心力
        omega_grid = 2 * np.pi * RPM_grid / 60
        R_c, R_ho, R_si = (d_calc/2)/1000, (p['do']/2)/1000, (p['di']/2)/1000
        
        dR_h_grid = (p['rho_h'] * omega_grid**2 * R_c / (4 * p['Eh']*1e6)) * ((3+p['vh'])*R_ho**2 + (1-p['vh'])*R_c**2)
        if p['di'] == 0:
            dR_s_grid = (p['rho_s'] * omega_grid**2 * R_c / (4 * p['Es']*1e6)) * ((1-p['vs'])*R_c**2)
        else:
            dR_s_grid = (p['rho_s'] * omega_grid**2 * R_c / (4 * p['Es']*1e6)) * ((3+p['vs'])*R_si**2 + (1-p['vs'])*R_c**2)
            
        centrifugal_grid = (dR_s_grid - dR_h_grid) * 2 * 1000

        # 動態最小過盈量網格
        delta_dyn_grid = delta_stat_min + thermal_grid + centrifugal_grid

        # 建立新視窗
        plot_win = tk.Toplevel(root)
        plot_win.title("動態失效邊界圖 (Temperature vs RPM)")
        plot_win.geometry("700x550")

        fig, ax = plt.subplots(figsize=(7, 5))
        
        # 繪製等高線：綠色代表安全(>0)，紅色代表打滑/脫離(<=0)
        # 設定 levels，讓 0 成為分界線
        cmap = plt.cm.RdYlGn
        levels = np.linspace(np.min(delta_dyn_grid)-0.01, np.max(delta_dyn_grid)+0.01, 50)
        cf = ax.contourf(T_grid, RPM_grid, delta_dyn_grid, levels=levels, cmap=cmap, vmin=-0.05, vmax=0.05)
        
        # 標示 0 過盈量邊界 (失效線)
        cs = ax.contour(T_grid, RPM_grid, delta_dyn_grid, levels=[0], colors='black', linewidths=2, linestyles='dashed')
        if len(cs.allsegs[0]) > 0:
            ax.clabel(cs, inline=True, fontsize=12, fmt="Slip Boundary (δ=0)")

        # 標示當前工作點
        ax.plot(p['To'], p['rpm'], marker='*', color='blue', markersize=15, label='Current Operating Point')
        
        ax.set_title("Interference Fit Dynamic Envelope (Min. Interference)", fontweight='bold')
        ax.set_xlabel("Operating Temperature (°C)")
        ax.set_ylabel("Speed (RPM)")
        ax.grid(True, linestyle=':', alpha=0.6)
        ax.legend()
        fig.colorbar(cf, ax=ax, label="Dynamic Interference $\delta$ (mm)")

        canvas = FigureCanvasTkAgg(fig, master=plot_win)
        canvas.draw()
        canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

    except Exception as e:
        messagebox.showerror("繪圖錯誤", str(e))

# ==========================================
# 匯出匯入 (JSON)
# ==========================================
def export_json():
    data = {k: v.get() for k, v in entries.items()}
    path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
    if path:
        with open(path, 'w', encoding='utf-8') as f: json.dump(data, f, indent=4)
        messagebox.showinfo("成功", "參數已匯出！")

def import_json():
    path = filedialog.askopenfilename(filetypes=[("JSON files", "*.json")])
    if path:
        with open(path, 'r', encoding='utf-8') as f: data = json.load(f)
        for k, v in data.items():
            if k in entries: entries[k].delete(0, tk.END); entries[k].insert(0, str(v))
        messagebox.showinfo("成功", "參數已匯入！")

# ==========================================
# UI 介面建立
# ==========================================
root = tk.Tk()
root.title("異材質動態軸孔過盈配合計算器 (支援失效邊界分析)")
root.geometry("1100x850")
style = ttk.Style()
style.theme_use('clam')
style.configure("TLabel", padding=2, font=("Arial", 10))
style.configure("Result.TLabel", font=("Arial", 10, "bold"), foreground="#0052cc")
style.configure("Action.TButton", font=("Arial", 11, "bold"), foreground="white", background="#0052cc")
style.configure("Plot.TButton", font=("Arial", 11, "bold"), foreground="white", background="#2e7d32")

frame_main = ttk.Frame(root, padding="10")
frame_main.pack(fill=tk.BOTH, expand=True)

frame_left = ttk.Frame(frame_main)
frame_left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=5)
frame_right = ttk.Frame(frame_main)
frame_right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=5)

entries = {}
labels_text = {}

def create_section(parent, title, fields):
    lf = ttk.LabelFrame(parent, text=title)
    lf.pack(fill=tk.X, pady=4, ipady=2)
    for i, (key, label, default) in enumerate(fields):
        ttk.Label(lf, text=label).grid(row=i, column=0, sticky=tk.W, padx=5, pady=1)
        ent = ttk.Entry(lf, width=10)
        ent.insert(0, default)
        ent.grid(row=i, column=1, sticky=tk.E, padx=5, pady=1)
        entries[key] = ent
        labels_text[key] = label
    return lf

# --- 左側：輸入區 ---
create_section(frame_left, "⚙️ 幾何與公差 (mm)", [
    ('ds', "軸公稱外徑:", "50"), ('s_up', "軸上偏差:", "0.042"), ('s_low', "軸下偏差:", "0.026"), ('di', "軸內徑 (實心填0):", "0"),
    ('dh', "孔公稱內徑:", "50"), ('h_up', "孔上偏差:", "0.025"), ('h_low', "孔下偏差:", "0"), ('do', "孔外徑:", "100"), ('L', "接觸長度:", "40")
])
create_section(frame_left, "🔬 軸(內件) 材質", [
    ('Es', "彈性模數(MPa):", "200000"), ('vs', "蒲松比:", "0.3"), ('alpha_s', "熱膨脹(10^-6/°C):", "12.0"), ('rho_s', "密度(kg/m³):", "7850")
])
create_section(frame_left, "🔬 孔(外件) 材質", [
    ('Eh', "彈性模數(MPa):", "69000"), ('vh', "蒲松比:", "0.33"), ('alpha_h', "熱膨脹(10^-6/°C):", "23.6"), ('rho_h', "密度(kg/m³):", "2700")
])
create_section(frame_left, "🔥 組裝與運轉工況", [
    ('Ta', "環境室溫 (°C):", "20"), ('clearance', "純熱套目標間隙 (mm):", "0.02"),
    ('T_hub_assy', "組裝時_孔加熱至 (°C):", "80"), ('T_shaft_assy', "組裝時_軸冷卻至 (°C):", "20"),
    ('To', "機台工作溫度 (°C):", "120"), ('rpm', "機台最高轉速 (RPM):", "15000"), ('mu', "摩擦係數:", "0.12")
])

frame_actions = ttk.Frame(frame_left)
frame_actions.pack(fill=tk.X, pady=5)
ttk.Button(frame_actions, text="📥 匯入", command=import_json).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
ttk.Button(frame_actions, text="📤 匯出", command=export_json).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=2)
ttk.Button(frame_left, text="🚀 執行運算", command=calculate_fit, style="Action.TButton").pack(fill=tk.X, ipady=5, pady=5)
ttk.Button(frame_left, text="📊 繪製動態失效邊界圖", command=plot_failure_map, style="Plot.TButton").pack(fill=tk.X, ipady=5)

# --- 右側：輸出區 ---
def create_output(parent, label_text, text_var):
    frm = ttk.Frame(parent); frm.pack(fill=tk.X, pady=2, padx=5)
    ttk.Label(frm, text=label_text).pack(side=tk.LEFT)
    lbl = ttk.Label(frm, textvariable=text_var, style="Result.TLabel")
    lbl.pack(side=tk.RIGHT)
    return lbl

var_stat_max = tk.StringVar(value="-"); var_stat_P = tk.StringVar(value="-")
var_stat_sigh = tk.StringVar(value="-"); var_stat_sigs = tk.StringVar(value="-")
var_stat_F = tk.StringVar(value="-")

var_pure_hub = tk.StringVar(value="-"); var_pure_shaft = tk.StringVar(value="-")
var_assy_F = tk.StringVar(value="-")

var_dyn_comp = tk.StringVar(value="-"); var_dyn_min = tk.StringVar(value="-")
var_dyn_Tmin = tk.StringVar(value="-")

f_stat = ttk.LabelFrame(frame_right, text="🛠️ 靜態極端應力 (評估材料破壞)")
f_stat.pack(fill=tk.X, pady=5, ipady=2)
create_output(f_stat, "最大靜態過盈量:", var_stat_max)
create_output(f_stat, "最大接觸壓力:", var_stat_P)
create_output(f_stat, "孔內緣最大應力:", var_stat_sigh)
create_output(f_stat, "軸最大應力:", var_stat_sigs)
create_output(f_stat, "純暴力冷壓所需力量:", var_stat_F)

f_assy = ttk.LabelFrame(frame_right, text="🔥 組裝工法評估")
f_assy.pack(fill=tk.X, pady=5, ipady=2)
ttk.Label(f_assy, text="[方案A] 純熱套配合 (零壓入力)", foreground="gray", font=("Arial", 9)).pack(anchor=tk.W, padx=5)
create_output(f_assy, "若只加熱孔，需達溫度:", var_pure_hub)
create_output(f_assy, "若只冷卻軸，需達溫度:", var_pure_shaft)
ttk.Label(f_assy, text="[方案B] 混合工法 (依左側加熱/冷卻設定)", foreground="gray", font=("Arial", 9)).pack(anchor=tk.W, padx=5, pady=(5,0))
create_output(f_assy, "降載後所需壓入力:", var_assy_F)

f_dyn = ttk.LabelFrame(frame_right, text="🚀 動態運轉極值 (評估打滑)")
f_dyn.pack(fill=tk.X, pady=5, ipady=2)
create_output(f_dyn, "工況環境補償量:", var_dyn_comp)
create_output(f_dyn, "最鬆動態過盈量:", var_dyn_min)
var_dyn_Tmin_label = create_output(f_dyn, "保證不打滑之最小扭矩:", var_dyn_Tmin)

root.mainloop()