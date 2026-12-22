# -*- coding: utf-8 -*-
"""
acTyreRotate v1.0 — Transparent Tyre HUD with Center-Symmetric Elastic Slip Bar in Outermost Strip

Ultra-slim tyre-only transparent HUD (152x222 logical, zero black box, zero brake discs, zero slip text):
  * Pure official ac & acsys.CS API only — zero shared-memory reads or native extensions
    (100% conflict-free with Real Penalty / RP and all third-party plugins!)
  * Completely transparent UI background by default (ac.drawBackground=0 & setBackgroundOpacity=0.0)
  * 4 Three-Strip Rounded Tyres ONLY (3 equal 19px strips per tyre, zero extra external bars):
      - Outermost strip (left of FL/RL, right of FR/RR): Transparent interior with crisp contour outline,
        filled full-width by a spring-damper Center-Symmetric Elastic Slip Bar that expands/contracts
        symmetrically up & down from center and shifts color:
          Normal controlled slip = Green (inside subtle upper/lower 1.0 peak-limit reference ticks)
          Peak slip / grip apex  = Yellow (expanding symmetrically to meet the 1.0 reference ticks)
          Over-limit slide       = Orange (pushing past the reference ticks toward strip ends)
          Lockup / spin / loss   = Red (filling 100% of the outermost strip + glowing border; lift = hollow red frame)
      - Middle & Inner strips: Live tyre temperature color + middle-strip PSI inflation cue
        with shadowed core temp digits (glQuadTextured) centered cleanly over the thermal strips
  * Live in-game -/+ size scaling (50%..250%) synced with Content Manager Settings
"""

import math
import os
import traceback

import ac
import acsys


APP_NAME = "acTyreRotate"
APP_DIR = os.path.dirname(os.path.abspath(__file__))
GLYPH_PREFIX = "apps/python/acTyreRotate/g/"


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a, b, t):
    return a + (b - a) * t


def _sample_stops(stops, value, alpha=1.0):
    v = float(value)
    a = _clamp(float(alpha), 0.0, 1.0)
    if v <= stops[0][0]:
        c = stops[0][1]
        return (c[0], c[1], c[2], a)
    if v >= stops[-1][0]:
        c = stops[-1][1]
        return (c[0], c[1], c[2], a)
    for i in range(len(stops) - 1):
        x0, c0 = stops[i]
        x1, c1 = stops[i + 1]
        if x0 <= v <= x1:
            t = (v - x0) / (x1 - x0) if (x1 - x0) > 1e-6 else 0.0
            return (_clamp(_lerp(c0[0], c1[0], t), 0.0, 1.0),
                    _clamp(_lerp(c0[1], c1[1], t), 0.0, 1.0),
                    _clamp(_lerp(c0[2], c1[2], t), 0.0, 1.0), a)
    c = stops[-1][1]
    return (c[0], c[1], c[2], a)


def _vec4(raw, default_val=0.0, min_val=0.0):
    if raw is None:
        return [default_val] * 4
    try:
        vals = list(raw)
    except Exception:
        return [default_val] * 4
    if len(vals) < 4:
        return [default_val] * 4
    out = []
    for i in range(4):
        try:
            v = float(vals[i])
        except Exception:
            v = default_val
        if math.isnan(v) or math.isinf(v) or v < min_val:
            v = min_val
        out.append(v)
    return out


# =============================================================================
# 1. INI / LUT Parser + Per-Car V10 tyres.ini Physics Loader (Disk Only)
# =============================================================================

def parse_ini_text(text):
    secs, cur = {}, None
    for raw in (text or "").splitlines():
        line = raw.split(";")[0].split("#")[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            cur = line[1:-1].strip().upper()
            secs[cur] = {}
        elif "=" in line and cur is not None:
            k, v = line.split("=", 1)
            secs[cur][k.strip().upper()] = v.strip().strip('"').strip("'")
    return secs


def parse_lut_text(text):
    pts = []
    for raw in (text or "").splitlines():
        line = raw.split(";")[0].split("#")[0].strip()
        if "|" in line:
            k_s, v_s = line.split("|", 1)
            try:
                k, v = float(k_s.strip()), float(v_s.strip())
                pts.append((k, v / 100.0 if v > 5.0 else v))
            except Exception:
                pass
    pts.sort(key=lambda p: p[0])
    return pts


def interp_lut(pts, x):
    if not pts:
        return 1.0
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        if x0 <= x <= x1:
            return y0 + ((x - x0) / (x1 - x0)) * (y1 - y0) if (x1 - x0) > 1e-6 else y0
    return 1.0


def _ini_float(sec, key, fb):
    try:
        return float(sec[key])
    except Exception:
        return float(fb)


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read()
    except Exception:
        return None


def default_axle_physics(default_psi=26.5):
    return {
        "from_ini": False, "fz0": 3200.0, "peak_angle_deg": 9.5, "ls_expy": 0.82,
        "dcamber0": 0.0, "dcamber1": 0.0, "dcamber_lut": [],
        "ideal_psi": float(default_psi), "opt_temp_min": 78.0, "opt_temp_max": 96.0, "opt_temp_fade": 22.0,
    }


def load_car_axle_physics(ac_root, car_name, compound_short, axle="FRONT", default_psi=26.5):
    phys = default_axle_physics(default_psi)
    if not ac_root or not car_name:
        return phys
    data_dir = os.path.join(ac_root, "content", "cars", car_name, "data")
    ini_txt = _read_text(os.path.join(data_dir, "tyres.ini"))
    if not ini_txt:
        return phys
    secs = parse_ini_text(ini_txt)
    axle_u = axle.upper()
    cands = [axle_u] + ["{}_{}".format(axle_u, i) for i in range(1, 10)]
    target = (compound_short or "").strip().upper()
    matched = None
    if target:
        for sec in cands:
            if sec in secs and secs[sec].get("SHORT_NAME", "").strip().upper() == target:
                matched = sec
                break
    if matched is None and "COMPOUND_DEFAULT" in secs:
        try:
            idx = int(secs["COMPOUND_DEFAULT"].get("INDEX", "0"))
            sec = axle_u if idx == 0 else "{}_{}".format(axle_u, idx)
            if sec in secs:
                matched = sec
        except Exception:
            pass
    if matched is None and axle_u in secs:
        matched = axle_u
    if not matched or matched not in secs:
        return phys

    sd = secs[matched]
    phys["from_ini"] = True
    fz0 = _ini_float(sd, "FZ0", 3200.0)
    if fz0 > 200.0:
        phys["fz0"] = fz0
    pk = _ini_float(sd, "FRICTION_LIMIT_ANGLE", 9.5)
    if 1.0 < pk < 35.0:
        phys["peak_angle_deg"] = pk
    lse = _ini_float(sd, "LS_EXPY", 0.82)
    if 0.2 < lse <= 1.2:
        phys["ls_expy"] = lse
    phys["dcamber0"] = _ini_float(sd, "DCAMBER_0", 0.0)
    phys["dcamber1"] = _ini_float(sd, "DCAMBER_1", 0.0)
    psi = _ini_float(sd, "PRESSURE_IDEAL", default_psi)
    if 12.0 <= psi <= 50.0:
        phys["ideal_psi"] = psi

    dc_lut = sd.get("DCAMBER_LUT", "").strip()
    if dc_lut and dc_lut.lower() not in ("no", "none", "empty.lut"):
        txt = _read_text(os.path.join(data_dir, dc_lut))
        if txt:
            phys["dcamber_lut"] = parse_lut_text(txt)

    t_sec = "THERMAL_" + matched
    if t_sec in secs:
        t_lut = secs[t_sec].get("PERFORMANCE_CURVE", "").strip()
        txt = _read_text(os.path.join(data_dir, t_lut)) if t_lut else None
        if txt:
            pts = parse_lut_text(txt)
            if pts:
                max_y = max(p[1] for p in pts)
                peaks = [p[0] for p in pts if p[1] >= max_y * 0.992]
                if peaks:
                    phys["opt_temp_min"] = min(peaks)
                    phys["opt_temp_max"] = max(min(peaks) + 6.0, max(peaks))
                    hots = [p[0] for p in pts if p[0] > phys["opt_temp_max"] and p[1] < max_y * 0.96]
                    if hots:
                        phys["opt_temp_fade"] = _clamp(min(hots) - phys["opt_temp_max"], 10.0, 35.0)
    return phys


# =============================================================================
# 2. Settings Store (Content Manager settings_defaults.ini + settings.ini)
# =============================================================================

_FLOAT_RULES = (
    ("SETTINGS", "TARGET_PSI", "target_psi", 26.5, 15.0, 45.0),
    ("THRESHOLDS", "LIMIT_GREEN", "limit_green", 0.78, 0.35, 0.95),
    ("THRESHOLDS", "LIMIT_YELLOW", "limit_yellow", 1.00, 0.65, 1.35),
    ("THRESHOLDS", "LIMIT_ORANGE", "limit_orange", 1.32, 0.95, 2.20),
    ("THRESHOLDS", "LIMIT_RED", "limit_red", 1.72, 1.20, 3.00),
    ("THRESHOLDS", "LIMIT_MAX", "limit_max", 1.95, 1.40, 4.00),
)


class SettingsStore(object):

    def __init__(self, app_dir):
        self.defaults_path = os.path.join(app_dir, "settings_defaults.ini")
        self.user_path = os.path.join(app_dir, "settings.ini")
        self.data = self._defaults()

    def _defaults(self):
        return {
            "scale": 1.00, "card_bg_opacity": 0.0,
            "target_psi": 26.5, "elastic_damping": 0.52,
            "limit_green": 0.78, "limit_yellow": 1.00, "limit_orange": 1.32, "limit_red": 1.72, "limit_max": 1.95,
        }

    def load(self):
        d = self._defaults()
        for path in (self.defaults_path, self.user_path):
            txt = _read_text(path)
            if not txt:
                continue
            secs = parse_ini_text(txt)
            st = secs.get("SETTINGS", {})
            if "SCALE" in st:
                r = _ini_float(st, "SCALE", 100.0)
                d["scale"] = _clamp(r if r <= 5.0 else r / 100.0, 0.50, 2.50)
            if "CARD_BG_OPACITY" in st:
                r = _ini_float(st, "CARD_BG_OPACITY", 0.0)
                d["card_bg_opacity"] = _clamp(r if r <= 1.0 else r / 100.0, 0.0, 1.0)
            if "ELASTIC_DAMPING" in st:
                r = _ini_float(st, "ELASTIC_DAMPING", 52.0)
                d["elastic_damping"] = _clamp(r if r <= 1.5 else r / 100.0, 0.30, 1.00)
            for sec, ini_k, dst_k, fb, lo, hi in _FLOAT_RULES:
                if ini_k in secs.get(sec, {}):
                    d[dst_k] = _clamp(_ini_float(secs[sec], ini_k, fb), lo, hi)
        self.data = d
        return d

    def save(self):
        d = self.data
        txt = (
            "[SETTINGS]\n"
            "scale = {:.1f}\ncard_bg_opacity = {:.1f}\n"
            "target_psi = {:.1f}\nelastic_damping = {:.1f}\n\n"
            "[THRESHOLDS]\n"
            "limit_green = {:.2f}\nlimit_yellow = {:.2f}\nlimit_orange = {:.2f}\n"
            "limit_red = {:.2f}\nlimit_max = {:.2f}\n"
        ).format(
            d["scale"] * 100.0, d["card_bg_opacity"] * 100.0,
            d["target_psi"], d["elastic_damping"] * 100.0,
            d["limit_green"], d["limit_yellow"], d["limit_orange"], d["limit_red"], d["limit_max"],
        )
        try:
            with open(self.user_path, "w", encoding="utf-8") as fh:
                fh.write(txt)
        except Exception:
            pass


# =============================================================================
# 3. Color Mapping Engines
# =============================================================================

class SlipColorMapper(object):

    def __init__(self, cfg=None):
        c = cfg or {}
        g = _clamp(float(c.get("limit_green", 0.78)), 0.30, 0.95)
        y = max(float(c.get("limit_yellow", 1.00)), g + 0.08)
        o = max(float(c.get("limit_orange", 1.32)), y + 0.12)
        r = max(float(c.get("limit_red", 1.72)), o + 0.15)
        m = max(float(c.get("limit_max", 1.95)), r + 0.10)
        self.green_end, self.yellow_at, self.red_at, self.max_val = g, y, r, m
        self.stops = (
            (0.00, (0.14, 0.82, 0.30)), (0.35, (0.18, 0.90, 0.28)), (g, (0.22, 0.94, 0.24)),
            (y, (0.88, 0.72, 0.06)), (o, (0.90, 0.36, 0.04)), (r, (0.84, 0.10, 0.08)), (m, (0.90, 0.04, 0.12)),
        )

    def map_val(self, sat, alpha=1.0):
        return _sample_stops(self.stops, sat, alpha)

    def glow_alpha(self, sat):
        v = float(sat)
        if v <= self.green_end:
            return 0.0
        if v <= self.yellow_at:
            return _lerp(0.0, 0.28, (v - self.green_end) / max(0.05, self.yellow_at - self.green_end))
        return _clamp(_lerp(0.28, 0.92, (v - self.yellow_at) / max(0.15, self.red_at - self.yellow_at)), 0.0, 0.95)


def map_tyre_temp_color(temp_c, axle_phys=None, alpha=0.98):
    t_min = float(axle_phys.get("opt_temp_min", 78.0)) if axle_phys else 78.0
    t_max = float(axle_phys.get("opt_temp_max", 96.0)) if axle_phys else 96.0
    fade = max(12.0, float(axle_phys.get("opt_temp_fade", 22.0))) if axle_phys else 22.0
    stops = (
        (t_min - fade * 1.35, (0.05, 0.30, 0.76)), (t_min - fade * 0.58, (0.02, 0.54, 0.62)),
        (t_min, (0.14, 0.84, 0.28)), (t_max, (0.18, 0.88, 0.22)),
        (t_max + fade * 0.48, (0.78, 0.60, 0.04)), (t_max + fade * 0.95, (0.82, 0.32, 0.04)),
        (t_max + fade * 1.45, (0.76, 0.08, 0.08)),
    )
    return _sample_stops(stops, temp_c, alpha)


# =============================================================================
# 4. Elastic Spring-Damper Slip-Angle, Thermal & Pressure Tracker
# =============================================================================

class TyreTracker(object):
    """Computes V10 slip-angle saturation and drives a spring-damper elastic orb per wheel."""

    def __init__(self, target_psi=26.5, elastic_damping=0.52):
        self.target_psi = float(target_psi)
        self.zeta = _clamp(float(elastic_damping), 0.30, 1.00)
        self.omega = 26.0  # Snappy spring natural frequency (rad/s)

        self.front_phys = default_axle_physics(self.target_psi)
        self.rear_phys = default_axle_physics(self.target_psi)

        self.smooth_sat = [0.0] * 4
        self.elastic_sat = [0.0] * 4     # Spring-damper elastic orb amplitude (can slightly rebound!)
        self.elastic_vel = [0.0] * 4
        self.peak_sat = [0.0] * 4
        self.peak_timer = [0.0] * 4
        self.wheel_lift = [False] * 4

        self.pressures = [26.0] * 4
        self.core_temps = [65.0] * 4

    def set_axle_physics(self, front_phys, rear_phys):
        if front_phys:
            self.front_phys = dict(front_phys)
        if rear_phys:
            self.rear_phys = dict(rear_phys)

    def get_axle_phys(self, idx):
        return self.front_phys if idx < 2 else self.rear_phys

    def get_ideal_psi(self, idx):
        axle = self.get_axle_phys(idx)
        return float(axle["ideal_psi"]) if axle.get("from_ini") else self.target_psi

    def update(self, raw_loads, speed_kmh, dt, raw_ndslip=None, raw_slip_angles=None, raw_slip_ratios=None,
               camber_rad=None, pressures=None, core_temps=None):
        dt = _clamp(float(dt) if (dt is not None and not math.isnan(dt)) else 0.016, 0.0, 0.15)
        loads = _vec4(raw_loads, 0.0, 0.0)
        ndslip = [abs(v) for v in _vec4(raw_ndslip, 0.0, -50.0)] if raw_ndslip is not None else [0.0] * 4
        slip_deg = [abs(v) for v in _vec4(raw_slip_angles, 0.0, -180.0)] if raw_slip_angles is not None else [0.0] * 4
        slip_rat = [abs(v) for v in _vec4(raw_slip_ratios, 0.0, -50.0)] if raw_slip_ratios is not None else [0.0] * 4
        cambers = _vec4(camber_rad, 0.0, -1.5) if camber_rad is not None else [0.0] * 4

        try:
            spd = abs(float(speed_kmh))
            spd = 0.0 if (math.isnan(spd) or math.isinf(spd)) else spd
        except Exception:
            spd = 0.0

        if pressures is not None:
            pc = _vec4(pressures)
            if max(pc) > 0.5:
                self.pressures = pc
        if core_temps is not None:
            cc = _vec4(core_temps)
            if max(cc) > 0.5:
                self.core_temps = cc

        # Sub-step spring-damper integration so elastic bounce stays stable at any frame rate
        steps = max(1, int(math.ceil(dt / 0.008)))
        sdt = (dt / float(steps)) if dt > 0.0 else 0.0
        w2 = self.omega * self.omega
        c_damp = 2.0 * self.zeta * self.omega

        for i in range(4):
            load_n = loads[i]
            axle = self.get_axle_phys(i)
            if load_n < 35.0:
                raw_sat, self.wheel_lift[i] = 0.0, (spd > 15.0)
            elif spd < 4.0 and ndslip[i] < 1.20 and slip_rat[i] < 0.25:
                raw_sat, self.wheel_lift[i] = 0.0, False
            else:
                self.wheel_lift[i] = False
                if axle.get("from_ini"):
                    fz0 = max(200.0, float(axle["fz0"]))
                    lf = math.pow(max(0.1, load_n / fz0), float(axle["ls_expy"]) - 1.0)
                    der = (1.0 - 0.30 * (1.0 - load_n / fz0)) if load_n < fz0 else 1.0
                    eff_c = cambers[i] if i in (0, 2) else -cambers[i]
                    if axle.get("dcamber_lut"):
                        cf = max(0.15, interp_lut(axle["dcamber_lut"], math.degrees(eff_c)))
                    elif axle["dcamber0"] != 0.0 or axle["dcamber1"] != 0.0:
                        ac_r = abs(eff_c)
                        cf = 1.0 / max(0.15, 1.0 + axle["dcamber0"] * ac_r - axle["dcamber1"] * ac_r * ac_r)
                    else:
                        cf = 1.0
                    lat_sat = (slip_deg[i] / max(2.0, float(axle["peak_angle_deg"]))) / max(0.15, lf * der * cf)
                    comb = ndslip[i] * 0.92
                    if slip_rat[i] > 0.12:
                        comb = max(comb, 0.85 + (slip_rat[i] - 0.12) * 2.4)
                    raw_sat = max(lat_sat, comb)
                else:
                    raw_sat = ndslip[i]
                    if slip_rat[i] > 0.12:
                        raw_sat = max(raw_sat, 0.85 + (slip_rat[i] - 0.12) * 2.4)

            # Color stability EMA
            prev = self.smooth_sat[i]
            tau = 0.020 if raw_sat >= prev else 0.085
            cur = prev + ((1.0 - math.exp(-dt / tau)) if dt > 0.0 else 1.0) * (raw_sat - prev)
            self.smooth_sat[i] = cur

            # Elastic spring-damper radius state (tactile organic bounce!)
            pos, vel = self.elastic_sat[i], self.elastic_vel[i]
            target = min(raw_sat, 2.25)
            if sdt > 0.0:
                for _ in range(steps):
                    acc = w2 * (target - pos) - c_damp * vel
                    vel += acc * sdt
                    pos += vel * sdt
                    if pos < 0.0:
                        pos, vel = 0.0, -vel * 0.25
            else:
                pos, vel = target, 0.0
            self.elastic_sat[i] = _clamp(pos, 0.0, 2.35)
            self.elastic_vel[i] = vel

            # Transient peak ripple ring
            cand = max(cur, raw_sat)
            if cand >= self.peak_sat[i]:
                self.peak_sat[i], self.peak_timer[i] = cand, 1.05
            elif self.peak_timer[i] > 0.0:
                self.peak_timer[i] = max(0.0, self.peak_timer[i] - dt)
            else:
                self.peak_sat[i] = max(cur, self.peak_sat[i] - 1.25 * dt)


# =============================================================================
# 5. Ultra-Clean Transparent Tyre + Elastic Slip Circle Layout (176x222)
# =============================================================================

class LayoutMetrics(object):
    """Ultra-slim tyre-only layout (152x222): elastic slip circle embedded inside each tyre's transparent outer strip."""
    BASE_WIDTH, BASE_HEIGHT = 152.0, 222.0

    def __init__(self, scale=1.0):
        s = _clamp(float(scale), 0.50, 2.50)
        self.scale = s
        self.width, self.height, self.cx = int(round(152.0 * s)), int(round(222.0 * s)), 76.0 * s
        fy, ry, th, lcx, rcx = 26.0 * s, 130.0 * s, 66.0 * s, 40.0 * s, 112.0 * s

        # 4 Three-Strip Tyres (60px wide, 3 equal 19px strips):
        #   Left tyres:  [Outer 19px (transparent + symmetric slip bar)] | [Mid 19px] | [Inner 19px]
        #   Right tyres: [Inner 19px] | [Mid 19px] | [Outer 19px (transparent + symmetric slip bar)]
        self.tires = ((10.0 * s, fy, 60.0 * s, th), (82.0 * s, fy, 60.0 * s, th),
                      (10.0 * s, ry, 60.0 * s, th), (82.0 * s, ry, 60.0 * s, th))
        self.w_out = 19.0 * s
        self.w_mid = 19.0 * s
        self.w_in = 19.0 * s
        self.strip_gap = 1.5 * s

        # Center-symmetric elastic bar half-heights inside the 66px-tall transparent outermost strip
        self.bar_hh_min = 4.5 * s      # 9px centered green bar at low/zero slip
        self.bar_hh_ref = 21.5 * s     # 43px (~65% height) at exact 1.0 peak grip reference ticks
        self.bar_hh_max = th * 0.50    # 66px (100% full strip height) at lockup/oversteer

        # Native ac.addLabel coordinates (strictly in open transparent space — ZERO slip numbers!)
        self.psi_pos = ((lcx, 4.0 * s), (rcx, 4.0 * s), (lcx, 200.0 * s), (rcx, 200.0 * s))
        self.scale_text_pos = (self.cx, 105.5 * s)

        # Live scaling click hotspots (centered vertically at cy=111)
        self.zone_scale_down = (46.0 * s, 103.0 * s, 15.0 * s, 16.0 * s)
        self.zone_scale_up = (91.0 * s, 103.0 * s, 15.0 * s, 16.0 * s)

        self.font_psi = max(9, int(round(15.5 * s)))
        self.font_scale = max(7, int(round(10.0 * s)))
        self.shadow_off = max(1.0, 1.2 * s)


# =============================================================================
# 6. Pure OpenGL Vector + Elastic Circle + Shadowed Digit Glyph Renderer
# =============================================================================

def _rounded_perimeter(x, y, w, h, r_tl, r_tr, r_br, r_bl, segs=4):
    mr = min(w * 0.5, h * 0.5)
    r_tl, r_tr, r_br, r_bl = min(max(0.0, r_tl), mr), min(max(0.0, r_tr), mr), min(max(0.0, r_br), mr), min(max(0.0, r_bl), mr)
    pts = []
    for cx, cy, rad, a0, a1 in (
        (x + w - r_tr, y + r_tr, r_tr, -0.5 * math.pi, 0.0),
        (x + w - r_br, y + h - r_br, r_br, 0.0, 0.5 * math.pi),
        (x + r_bl, y + h - r_bl, r_bl, 0.5 * math.pi, math.pi),
        (x + r_tl, y + r_tl, r_tl, math.pi, 1.5 * math.pi),
    ):
        if rad <= 0.2:
            pts.append((cx, cy))
        else:
            for k in range(segs + 1):
                ang = a0 + (a1 - a0) * (k / float(segs))
                pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    return pts


class VectorHudRenderer(object):

    def __init__(self, ac_mod, acsys_mod, layout, bg_opacity=0.0):
        self.ac, self.acsys, self.layout = ac_mod, acsys_mod, layout
        self.bg_opacity = _clamp(float(bg_opacity), 0.0, 1.0)
        self.glyphs = {}

    def load_glyphs(self):
        for ch in ("0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "d",
                   "p0", "p1", "p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9", "pd"):
            try:
                tid = self.ac.newTexture(GLYPH_PREFIX + ch + ".png")
                self.glyphs[ch] = tid if (tid is not None and tid >= 0) else -1
            except Exception:
                self.glyphs[ch] = -1

    def _quad(self, x, y, w, h, r, g, b, a):
        if w > 0.0 and h > 0.0 and a > 0.004:
            self.ac.glColor4f(r, g, b, a)
            self.ac.glQuad(x, y, w, h)

    def _fill_poly_fan(self, cx, cy, pts, r, g, b, a):
        n = len(pts)
        if n < 3 or a <= 0.004:
            return
        self.ac.glColor4f(r, g, b, a)
        gl_tri = self.acsys.GL.Triangles
        for i in range(n):
            p1, p2 = pts[i], pts[(i + 1) % n]
            self.ac.glBegin(gl_tri)
            self.ac.glVertex2f(cx, cy)
            self.ac.glVertex2f(p1[0], p1[1])
            self.ac.glVertex2f(p2[0], p2[1])
            self.ac.glEnd()

    def _fill_rr(self, x, y, w, h, rtl, rtr, rbr, rbl, r, g, b, a, segs=4):
        if w <= 0.0 or h <= 0.0 or a <= 0.004:
            return
        self._fill_poly_fan(x + w * 0.5, y + h * 0.5, _rounded_perimeter(x, y, w, h, rtl, rtr, rbr, rbl, segs), r, g, b, a)

    def _stroke_rr(self, x, y, w, h, rtl, rtr, rbr, rbl, thick, r, g, b, a, segs=4):
        if w <= 2.0 * thick or h <= 2.0 * thick or a <= 0.004:
            return
        outer = _rounded_perimeter(x, y, w, h, rtl, rtr, rbr, rbl, segs)
        ir = lambda rv: max(0.25, rv - thick) if rv > 0.2 else 0.0
        inner = _rounded_perimeter(
            x + thick, y + thick, w - 2.0 * thick, h - 2.0 * thick,
            ir(rtl), ir(rtr), ir(rbr), ir(rbl), segs
        )
        n = len(outer)
        if n < 3 or n != len(inner):
            return
        self.ac.glColor4f(r, g, b, a)
        gl_quad = self.acsys.GL.Quads
        for i in range(n):
            j = (i + 1) % n
            self.ac.glBegin(gl_quad)
            self.ac.glVertex2f(outer[i][0], outer[i][1])
            self.ac.glVertex2f(outer[j][0], outer[j][1])
            self.ac.glVertex2f(inner[j][0], inner[j][1])
            self.ac.glVertex2f(inner[i][0], inner[i][1])
            self.ac.glEnd()

    def render(self, tracker, slip_mapper):
        lay, s = self.layout, self.layout.scale

        # 1. Four 3-Strip Tyres (Outermost Strip = Transparent Frame + Center-Symmetric Slip Bar;
        #    Middle + Inner Strips = Solid Tyre Temp Color + Core Temp Digits ON TOP)
        for i in range(4):
            self._draw_tyre_with_elastic_strip(i, lay, tracker, slip_mapper)
            self._draw_psi_digits(i, lay, tracker)

        # 2. Minimal Centered Live Scale Pills (- / +)
        self._draw_scale_pill(lay.zone_scale_down, False, s)
        self._draw_scale_pill(lay.zone_scale_up, True, s)
        self.ac.glColor4f(1.0, 1.0, 1.0, 1.0)

    def _draw_scale_pill(self, rect, is_plus, s):
        x, y, w, h = rect
        rad = 3.5 * s
        self._fill_rr(x, y, w, h, rad, rad, rad, rad, 0.08, 0.08, 0.08, 0.56, 3)
        self._stroke_rr(x, y, w, h, rad, rad, rad, rad, max(0.8, 0.9 * s), 1.0, 1.0, 1.0, 0.65, 2)
        cx, cy, arm, th = x + w * 0.5, y + h * 0.5, max(2.2, 3.4 * s), max(1.2, 1.4 * s)
        self._quad(cx - arm, cy - th * 0.5, arm * 2.0, th, 1.0, 1.0, 1.0, 1.0)
        if is_plus:
            self._quad(cx - th * 0.5, cy - arm, th, arm * 2.0, 1.0, 1.0, 1.0, 1.0)

    def _sat_to_half_h(self, sat, lay, slip_mapper):
        y_at = max(0.4, slip_mapper.yellow_at)
        m_at = max(y_at + 0.3, slip_mapper.max_val)
        if sat <= y_at:
            return _lerp(lay.bar_hh_min, lay.bar_hh_ref, _clamp(sat / y_at, 0.0, 1.0))
        hh = _lerp(lay.bar_hh_ref, lay.bar_hh_max, _clamp((sat - y_at) / (m_at - y_at), 0.0, 1.0))
        return min(hh, lay.bar_hh_max)

    def _draw_symmetric_slip_bar(self, x_out, ty, w_out, th, is_left, rad, idx, lay, tracker, slip_mapper):
        """Full-width center-symmetric elastic bar expanding/contracting vertically inside the transparent outer strip."""
        s = lay.scale
        cy = ty + th * 0.5
        sat_col = tracker.smooth_sat[idx]
        sat_el = tracker.elastic_sat[idx]
        inset = max(1.2, 1.6 * s)

        if tracker.wheel_lift[idx]:
            lh = 9.5 * s
            rc = min(rad, lh)
            rtl, rtr, rbr, rbl = (rc, 0.0, 0.0, rc) if is_left else (0.0, rc, rc, 0.0)
            self._stroke_rr(x_out + inset, cy - lh, w_out - 2.0 * inset, lh * 2.0, rtl, rtr, rbr, rbl, max(1.4, 1.7 * s), 1.0, 0.16, 0.16, 0.96, 3)
            return

        hh = self._sat_to_half_h(sat_el, lay, slip_mapper)
        by, bh = cy - hh, hh * 2.0
        r, g, b, _ = slip_mapper.map_val(sat_col, 0.95)
        fill_a = _lerp(0.86, 0.96, _clamp(sat_col / slip_mapper.yellow_at, 0.0, 1.0))

        # Outer corners match the strip contour radius so the fill NEVER pokes outside rounded corners
        rc = min(rad, hh)
        rtl, rtr, rbr, rbl = (rc, 0.0, 0.0, rc) if is_left else (0.0, rc, rc, 0.0)
        self._fill_rr(x_out, by, w_out, bh, rtl, rtr, rbr, rbl, r, g, b, fill_a, 4)

        # Subtle center-axis luminance sheen
        gloss_h = min(bh * 0.22, 4.5 * s)
        self._quad(x_out + (rc * 0.35 if is_left else 0.0), cy - gloss_h * 0.5, w_out - rc * 0.35, gloss_h, 1.0, 1.0, 1.0, 0.12)

    def _draw_tyre_with_elastic_strip(self, idx, lay, tracker, slip_mapper):
        """
        3-strip rounded tyre:
          - Outermost strip (left on FL/RL, right on FR/RR): Transparent interior with crisp
            rounded contour outline, filled full-width by a center-symmetric elastic Slip Bar!
          - Middle strip (with PSI shift) + Inner strip: Solid live tyre temperature color,
            with shadowed core temp digits centered cleanly across them!
        """
        tx, ty, _, th = lay.tires[idx]
        s, gap, rad = lay.scale, lay.strip_gap, 7.5 * lay.scale
        w_out, w_mid, w_in = lay.w_out, lay.w_mid, lay.w_in
        axle = tracker.get_axle_phys(idx)
        c = map_tyre_temp_color(tracker.core_temps[idx], axle, 0.98)

        shift = _clamp(-(tracker.pressures[idx] - tracker.get_ideal_psi(idx)) * 2.2, -2.0, 4.5) * s
        my, mh = (ty + shift) if idx in (0, 1) else ty, max(12.0 * s, th - shift)
        is_left = idx in (0, 2)

        sc = slip_mapper.map_val(tracker.smooth_sat[idx], 1.0)
        over = tracker.smooth_sat[idx] >= slip_mapper.yellow_at
        ba = 0.95 if over else (0.58 if tracker.smooth_sat[idx] < slip_mapper.green_end else 0.84)
        bt = max(1.2, 1.55 * s) if over else max(1.0, 1.2 * s)
        br, bg, bb = (_lerp(0.92, sc[0], 0.72 if over else 0.45), _lerp(0.92, sc[1], 0.72 if over else 0.45), _lerp(0.92, sc[2], 0.72 if over else 0.45))

        if is_left:
            x_out = tx
            x_mid = x_out + w_out + gap
            x_in = x_mid + w_mid + gap
            # 1. Middle & Inner solid thermal strips
            self._fill_rr(x_mid, my, w_mid, mh, 1.5 * s, 1.5 * s, 1.5 * s, 1.5 * s, c[0], c[1], c[2], c[3], 2)
            self._fill_rr(x_in, ty, w_in, th, 0.0, rad, rad, 0.0, c[0], c[1], c[2], c[3], 4)
            self._quad(x_mid, my, w_mid, mh * 0.22, 1.0, 1.0, 1.0, 0.06)
            self._fill_rr(x_in, ty, w_in, th * 0.22, 0.0, rad, 0.0, 0.0, 1.0, 1.0, 1.0, 0.06, 3)
            # 2. Full-width center-symmetric elastic Slip Bar INSIDE transparent outermost strip
            self._draw_symmetric_slip_bar(x_out, ty, w_out, th, True, rad, idx, lay, tracker, slip_mapper)
            # 3. Crisp rounded-left outline of outermost strip drawn ON TOP
            self._stroke_rr(x_out, ty, w_out, th, rad, 0.0, 0.0, rad, bt, br, bg, bb, ba, 4)
            # 4. Core temp digits centered over the solid Middle+Inner thermal block
            self._draw_tyre_temp_digits(x_mid, ty, (x_in + w_in) - x_mid, th, idx, lay, tracker)
        else:
            x_in = tx
            x_mid = x_in + w_in + gap
            x_out = x_mid + w_mid + gap
            # 1. Inner & Middle solid thermal strips
            self._fill_rr(x_in, ty, w_in, th, rad, 0.0, 0.0, rad, c[0], c[1], c[2], c[3], 4)
            self._fill_rr(x_mid, my, w_mid, mh, 1.5 * s, 1.5 * s, 1.5 * s, 1.5 * s, c[0], c[1], c[2], c[3], 2)
            self._fill_rr(x_in, ty, w_in, th * 0.22, rad, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.06, 3)
            self._quad(x_mid, my, w_mid, mh * 0.22, 1.0, 1.0, 1.0, 0.06)
            # 2. Full-width center-symmetric elastic Slip Bar INSIDE transparent outermost strip
            self._draw_symmetric_slip_bar(x_out, ty, w_out, th, False, rad, idx, lay, tracker, slip_mapper)
            # 3. Crisp rounded-right outline of outermost strip drawn ON TOP
            self._stroke_rr(x_out, ty, w_out, th, 0.0, rad, rad, 0.0, bt, br, bg, bb, ba, 4)
            # 4. Core temp digits centered over the solid Inner+Middle thermal block
            self._draw_tyre_temp_digits(x_in, ty, (x_mid + w_mid) - x_in, th, idx, lay, tracker)

    def _draw_psi_digits(self, idx, lay, tracker):
        """Pure-white soft geometric (Century Gothic Medium) PSI readout rendered via glQuadTextured."""
        s = lay.scale
        cx, top_y = lay.psi_pos[idx]
        p_str = "{:.1f}".format(_clamp(tracker.pressures[idx], 0.0, 99.9))
        keys = ["pd" if ch == "." else ("p" + ch) for ch in p_str]
        gh = 18.2 * s
        dw = 12.8 * s
        dot_w = 6.4 * s
        adv_d = 10.0 * s
        adv_dot = 4.8 * s

        widths = [dot_w if k == "pd" else dw for k in keys]
        advs = [adv_dot if k == "pd" else adv_d for k in keys]
        total_w = sum(advs[:-1]) + widths[-1]
        cur_x = cx - total_w * 0.5
        gy = top_y

        self.ac.glColor4f(1.0, 1.0, 1.0, 1.0)
        for k, gw, adv in zip(keys, widths, advs):
            tid = self.glyphs.get(k, -1)
            if tid >= 0:
                self.ac.glQuadTextured(cur_x, gy, gw, gh, tid)
            cur_x += adv

    def _draw_tyre_temp_digits(self, bx, by, bw, bh, idx, lay, tracker):
        s = lay.scale
        temp_str = "{:.0f}".format(_clamp(tracker.core_temps[idx], 0.0, 999.0))
        keys = list(temp_str) + ["d"]
        compact = 0.72 if len(temp_str) >= 3 else 0.92
        gh = 19.5 * s * compact
        dw = 12.2 * s * compact
        deg_w = 8.0 * s * compact
        adv_d = 9.8 * s * compact
        adv_deg = 6.4 * s * compact

        widths = [deg_w if k == "d" else dw for k in keys]
        advs = [adv_deg if k == "d" else adv_d for k in keys]
        total_w = sum(advs[:-1]) + widths[-1]
        cur_x = bx + (bw - total_w) * 0.5 + 0.4 * s
        gy = by + (bh - gh) * 0.5

        self.ac.glColor4f(1.0, 1.0, 1.0, 1.0)
        for k, gw, adv in zip(keys, widths, advs):
            tid = self.glyphs.get(k, -1)
            if tid >= 0:
                self.ac.glQuadTextured(cur_x, gy, gw, gh, tid)
            cur_x += adv


# =============================================================================
# 7. Main Assetto Corsa Python App Controller (100% Official API, Transparent UI)
# =============================================================================

class AcTyreRotateApp(object):

    def __init__(self):
        self.window, self.is_active, self._dirty_size, self.ui_accum = 0, True, True, 0.0
        self.car_name, self.last_compound = "", None
        self.store = SettingsStore(APP_DIR)
        self.cfg = self.store.load()
        self.scale = self.cfg["scale"]
        self.bg_opacity = self.cfg["card_bg_opacity"]

        self.slip_mapper = SlipColorMapper(self.cfg)
        self.layout = LayoutMetrics(scale=self.scale)
        self.renderer = VectorHudRenderer(ac, acsys, self.layout, bg_opacity=self.bg_opacity)
        self.tracker = TyreTracker(target_psi=self.cfg["target_psi"], elastic_damping=self.cfg["elastic_damping"])

    def initialize(self):
        self._refresh_car_physics(force=True)
        self.window = ac.newApp(APP_NAME)
        ac.setTitle(self.window, "")
        ac.setIconPosition(self.window, 0, -10000)
        self._apply_window_bg()

        self.renderer.load_glyphs()
        self._create_controls()
        self._apply_layout()
        ac.addRenderCallback(self.window, on_render)
        try:
            ac.addOnAppActivatedListener(self.window, on_app_activated)
            ac.addOnAppDismissedListener(self.window, on_app_dismissed)
        except Exception:
            pass
        ac.log("[acTyreRotate] v1.0 ready (car={}, scale={:.0f}%, transparent, symmetric-outer-bar)".format(self.car_name, self.scale * 100.0))

    def _apply_window_bg(self):
        """Force fully transparent window background by default (no black card, no hover flash)."""
        if self.bg_opacity <= 0.005:
            try:
                ac.drawBackground(self.window, 0)
            except Exception:
                pass
            ac.setBackgroundOpacity(self.window, 0.0)
        else:
            try:
                ac.drawBackground(self.window, 1)
                ac.setBackgroundColor(self.window, 0.04, 0.05, 0.07)
            except Exception:
                pass
            ac.setBackgroundOpacity(self.window, self.bg_opacity)
        ac.drawBorder(self.window, 0)

    def _refresh_car_physics(self, force=False):
        try:
            car = ac.getCarName(0) or "unknown_car"
        except Exception:
            car = "unknown_car"
        try:
            comp = ac.getCarTyreCompound(0) or ""
        except Exception:
            comp = ""
        if not force and car == self.car_name and comp == self.last_compound:
            return
        self.car_name, self.last_compound = car, comp
        try:
            ac_root = os.path.dirname(os.path.dirname(os.path.dirname(APP_DIR)))
            self.tracker.set_axle_physics(
                load_car_axle_physics(ac_root, car, comp, "FRONT", self.cfg["target_psi"]),
                load_car_axle_physics(ac_root, car, comp, "REAR", self.cfg["target_psi"]),
            )
        except Exception:
            pass

    def _mk_lbl(self, txt, col):
        lbl = ac.addLabel(self.window, txt)
        ac.setFontAlignment(lbl, "center")
        ac.setFontColor(lbl, col[0], col[1], col[2], col[3])
        return lbl

    def _mk_sh_pair(self, txt, col):
        return self._mk_lbl(txt, (0.01, 0.02, 0.04, 0.92)), self._mk_lbl(txt, col)

    def _mk_btn(self, cb):
        b = ac.addButton(self.window, "")
        ac.drawBorder(b, 0)
        ac.setBackgroundOpacity(b, 0.0)
        ac.addOnClickedListener(b, cb)
        return b

    def _create_controls(self):
        w = (1.0, 1.0, 1.0, 1.0)
        self.lbl_scale_sh, self.lbl_scale = self._mk_sh_pair("{:.1f}x".format(self.scale), w)

        self.btn_scale_down = self._mk_btn(on_click_scale_down)
        self.btn_scale_up = self._mk_btn(on_click_scale_up)

    def _apply_layout(self):
        lay = LayoutMetrics(scale=self.scale)
        self.layout = self.renderer.layout = lay
        self._dirty_size = True
        off = lay.shadow_off
        ac.setSize(self.window, lay.width, lay.height)

        def put_pair(sh, fg, pos, sz):
            ac.setPosition(sh, int(round(pos[0] + off)), int(round(pos[1] + off)))
            ac.setFontSize(sh, int(sz))
            ac.setPosition(fg, int(round(pos[0])), int(round(pos[1])))
            ac.setFontSize(fg, int(sz))

        put_pair(self.lbl_scale_sh, self.lbl_scale, lay.scale_text_pos, lay.font_scale)
        stxt = "{:.1f}x".format(self.scale)
        ac.setText(self.lbl_scale_sh, stxt)
        ac.setText(self.lbl_scale, stxt)

        for btn, rect in ((self.btn_scale_down, lay.zone_scale_down), (self.btn_scale_up, lay.zone_scale_up)):
            ac.setPosition(btn, int(round(rect[0])), int(round(rect[1])))
            ac.setSize(btn, int(round(rect[2])), int(round(rect[3])))

    def _cs(self, name, default=None):
        try:
            return ac.getCarState(0, getattr(acsys.CS, name))
        except Exception:
            return default

    def update(self, delta_t):
        core_temps = self._cs("CurrentTyresCoreTemp")
        if core_temps is None:
            core_temps = self._cs("ThermalState")
        self.tracker.update(
            raw_loads=self._cs("Load"),
            speed_kmh=self._cs("SpeedKMH", 0.0),
            dt=delta_t,
            raw_ndslip=self._cs("NdSlip"),
            raw_slip_angles=self._cs("SlipAngle"),
            raw_slip_ratios=self._cs("SlipRatio"),
            camber_rad=self._cs("CamberRad"),
            pressures=self._cs("DynamicPressure"),
            core_temps=core_temps,
        )
        if not self.is_active:
            return
        self.ui_accum += delta_t
        if self.ui_accum >= 0.04:
            self.ui_accum = 0.0
            self._refresh_car_physics(force=False)
            self._refresh_labels()

    def _refresh_labels(self):
        pass

    def render(self, delta_t):
        if self._dirty_size:
            self._dirty_size = False
            ac.setSize(self.window, self.layout.width, self.layout.height)
        self._apply_window_bg()
        self.renderer.render(self.tracker, self.slip_mapper)

    def adjust_scale(self, delta):
        ns = _clamp(round(self.scale + delta, 2), 0.50, 2.50)
        if abs(ns - self.scale) > 1e-4:
            self.scale = self.cfg["scale"] = ns
            self._apply_layout()
            self.store.save()

    def shutdown(self):
        self.store.save()


_APP, _UPD_ERR, _RND_ERR = None, False, False


def acMain(ac_version):
    global _APP, _UPD_ERR, _RND_ERR
    _UPD_ERR = _RND_ERR = False
    try:
        _APP = AcTyreRotateApp()
        _APP.initialize()
    except Exception:
        ac.log("[acTyreRotate] Error in acMain:\n" + traceback.format_exc())
    return APP_NAME


def acUpdate(deltaT):
    global _UPD_ERR
    if _APP is not None:
        try:
            _APP.update(deltaT)
        except Exception:
            if not _UPD_ERR:
                _UPD_ERR = True
                ac.log("[acTyreRotate] Error in acUpdate:\n" + traceback.format_exc())


def acShutdown():
    if _APP is not None:
        try:
            _APP.shutdown()
        except Exception:
            ac.log("[acTyreRotate] Error in acShutdown:\n" + traceback.format_exc())


def on_render(deltaT):
    global _RND_ERR
    if _APP is not None:
        try:
            _APP.render(deltaT)
        except Exception:
            if not _RND_ERR:
                _RND_ERR = True
                ac.log("[acTyreRotate] Error in on_render:\n" + traceback.format_exc())


def on_app_activated(*args):
    if _APP is not None:
        _APP.is_active = True


def on_app_dismissed(*args):
    if _APP is not None:
        _APP.is_active = False


def on_click_scale_down(*args):
    if _APP is not None:
        _APP.adjust_scale(-0.10)


def on_click_scale_up(*args):
    if _APP is not None:
        _APP.adjust_scale(0.10)
