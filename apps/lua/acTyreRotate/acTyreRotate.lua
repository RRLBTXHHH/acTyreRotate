-- acTyreRotate v1.2 (CSP Lua)
-- 100% Transparent Tyre HUD:
--   * Zero shared-memory reads or native extensions (isolated CSP Lua sandbox, zero conflict with Real Penalty / RP)
--   * 4 Three-Strip Equal-Width Rounded Tyres:
--       - Outermost strip: transparent contour + full-width center-symmetric elastic slip bar
--         (Soft White 0..0.4 -> Bright Green 0.4..0.8 -> Green-Yellow Peak 0.8..1.1 -> Orange 1.1..2.5 -> Full Red >=2.5)
--       - Middle + Inner strips: live tyre temperature (Deep Blue -> Teal -> Bright Green -> Amber -> Orange -> Crimson)
--         + middle-strip PSI inflation shift + centered pure-white shadowed core temp digits
--   * 4 Outer Vertical Thin Tyre Wear Bars (AC + CMRT 100/98/96/94% WEAR_CURVE LUT + tyreWear fallback)
--   * Center Remaining Laps Prediction (CMRT LUT stint curve blended smoothly with live per-lap driving wear rate)
--   * Pure-white Century Gothic Medium PSI & live - / + scale controls (50% .. 250%)

local cfg = ac.storage({
    scale = 1.0,
    bgOpacity = 0.0,
    elasticDamping = 0.52,
    ndWhite = 0.40,
    ndGreen = 0.80,
    ndYellowMax = 1.10,
    ndRed = 2.50,
    peakHint = true,
})

-- DirectWrite fonts (Windows built-in, zero bundled font files)
local FONT_SOFT = ui.DWriteFont("Century Gothic;Weight=Medium")
local FONT_BOLD = ui.DWriteFont("Segoe UI;Weight=Bold")

local function dwriteSize(px)
    return px * (4.0 / 3.0)
end

local function clamp(v, lo, hi)
    if v < lo then return lo end
    if v > hi then return hi end
    return v
end

local function lerp(a, b, t)
    return a + (b - a) * t
end

local function sampleColor(stops, val, alpha)
    local n = #stops
    if val <= stops[1][1] then
        local c = stops[1][2]
        return rgbm(c[1], c[2], c[3], alpha)
    end
    for i = 1, n - 1 do
        local x0, c0 = stops[i][1], stops[i][2]
        local x1, c1 = stops[i + 1][1], stops[i + 1][2]
        if val <= x1 then
            local t = (x1 > x0) and clamp((val - x0) / (x1 - x0), 0.0, 1.0) or 0.0
            return rgbm(lerp(c0[1], c1[1], t), lerp(c0[2], c1[2], t), lerp(c0[3], c1[3], t), alpha)
        end
    end
    local c = stops[n][2]
    return rgbm(c[1], c[2], c[3], alpha)
end

-- ============================================================================
-- 1. Car Tyre Physics, Thermal & Wear LUT Loader (reads even encrypted data.acd)
-- ============================================================================

local compoundCache = {}
local activeCompound = nil

local function parseTempRange(lutName)
    if not lutName or lutName == "" then return nil, nil, nil end
    local lut = ac.DataLUT11.carData(0, lutName)
    if not lut then return nil, nil, nil end
    local b = lut:bounds()
    if not b or b.y == 0 then return nil, nil, nil end

    local bestY = -1e9
    local pts = {}
    local idx = 0
    while idx < 512 do
        local x = lut:getPointInput(idx)
        if x ~= x then break end -- NaN check
        local y = lut:getPointOutput(idx)
        pts[#pts + 1] = { x, y }
        if y > bestY then bestY = y end
        idx = idx + 1
    end
    if #pts == 0 or bestY <= 0 then return nil, nil, nil end

    local tMin, tMax = 1e9, -1e9
    for i = 1, #pts do
        if pts[i][2] >= bestY * 0.992 then
            if pts[i][1] < tMin then tMin = pts[i][1] end
            if pts[i][1] > tMax then tMax = pts[i][1] end
        end
    end
    if tMin > tMax then return nil, nil, nil end
    tMax = math.max(tMin + 6.0, tMax)

    local fade = 22.0
    for i = 1, #pts do
        if pts[i][1] > tMax and pts[i][2] < bestY * 0.96 then
            fade = clamp(pts[i][1] - tMax, 10.0, 35.0)
            break
        end
    end
    return tMin, tMax, fade
end

-- Build CMRT-style inverted wear milestones (100%, 98%, 96%, 94% grip -> vkm * 10)
local function parseWearMilestones(lutName)
    if not lutName or lutName == "" then return nil end
    local lut = ac.DataLUT11.carData(0, lutName)
    if not lut then return nil end
    local inv = ac.DataLUT11()
    local idx = 0
    local prevOut = 1e9
    local count = 0
    while idx < 512 do
        local inp = lut:getPointInput(idx)
        if inp ~= inp then break end
        local out = lut:getPointOutput(idx)
        if out <= prevOut then
            inv:add(out, inp)
            count = count + 1
        end
        prevOut = out
        idx = idx + 1
    end
    if count < 2 then return nil end
    local v94 = 10.0 * inv:get(94.0)
    local v96 = 10.0 * inv:get(96.0)
    local v98 = 10.0 * inv:get(98.0)
    local v100 = 10.0 * inv:get(100.0)
    if v94 <= 0.1 or v94 ~= v94 then return nil end
    return { v100 = v100, v98 = v98, v96 = v96, v94 = v94 }
end

local function makeDefaultAxle()
    return {
        fromIni = false,
        fz0 = 3200.0,
        peakAngle = 9.5,
        lsExpy = 0.82,
        dcamber0 = 0.0,
        dcamber1 = 0.0,
        dcamberLut = nil,
        idealPsi = 26.5,
        optMin = 78.0,
        optMax = 96.0,
        optFade = 22.0,
        wear = nil,
    }
end

local function loadCarTyreData()
    compoundCache = {}
    local ini = ac.INIConfig.carData(0, "tyres.ini")
    if not ini or not ini.sections then return end

    local sections = ini.sections
    for secName, sec in pairs(sections) do
        local sn = sec["SHORT_NAME"] and sec["SHORT_NAME"][1]
        if sn and sn ~= "" then
            local entry = compoundCache[sn]
            if not entry then
                entry = { front = makeDefaultAxle(), rear = makeDefaultAxle() }
                compoundCache[sn] = entry
            end
            local isFront = string.sub(secName, 1, 5) == "FRONT"
            local isRear = string.sub(secName, 1, 4) == "REAR"
            if isFront or isRear then
                local ax = isFront and entry.front or entry.rear
                ax.fromIni = true
                local fz0 = tonumber(sec["FZ0"] and sec["FZ0"][1])
                if fz0 and fz0 > 200.0 then ax.fz0 = fz0 end
                local pk = tonumber(sec["FRICTION_LIMIT_ANGLE"] and sec["FRICTION_LIMIT_ANGLE"][1])
                if pk and pk > 1.0 and pk < 35.0 then ax.peakAngle = pk end
                local lse = tonumber(sec["LS_EXPY"] and sec["LS_EXPY"][1])
                if lse and lse > 0.2 and lse <= 1.2 then ax.lsExpy = lse end
                ax.dcamber0 = tonumber(sec["DCAMBER_0"] and sec["DCAMBER_0"][1]) or 0.0
                ax.dcamber1 = tonumber(sec["DCAMBER_1"] and sec["DCAMBER_1"][1]) or 0.0
                local psi = tonumber(sec["PRESSURE_IDEAL"] and sec["PRESSURE_IDEAL"][1])
                if psi and psi >= 12.0 and psi <= 50.0 then ax.idealPsi = psi end
                local dcLut = sec["DCAMBER_LUT"] and sec["DCAMBER_LUT"][1]
                if dcLut and dcLut ~= "" and dcLut:lower() ~= "no" and dcLut:lower() ~= "none" and dcLut:lower() ~= "empty.lut" then
                    local dl = ac.DataLUT11.carData(0, dcLut)
                    if dl then ax.dcamberLut = dl end
                end
                local wc = sec["WEAR_CURVE"] and sec["WEAR_CURVE"][1]
                if wc and wc ~= "" then
                    ax.wear = parseWearMilestones(wc)
                end
            end
        end

        local perf = sec["PERFORMANCE_CURVE"] and sec["PERFORMANCE_CURVE"][1]
        if perf and perf ~= "" then
            local baseSecName = string.gsub(secName, "THERMAL_", "", 1)
            local baseSec = sections[baseSecName]
            local sn = baseSec and baseSec["SHORT_NAME"] and baseSec["SHORT_NAME"][1]
            if sn and sn ~= "" then
                local entry = compoundCache[sn]
                if not entry then
                    entry = { front = makeDefaultAxle(), rear = makeDefaultAxle() }
                    compoundCache[sn] = entry
                end
                local tMin, tMax, tFade = parseTempRange(perf)
                if tMin and tMax then
                    if string.sub(baseSecName, 1, 5) == "FRONT" then
                        entry.front.optMin, entry.front.optMax, entry.front.optFade = tMin, tMax, tFade
                    elseif string.sub(baseSecName, 1, 4) == "REAR" then
                        entry.rear.optMin, entry.rear.optMax, entry.rear.optFade = tMin, tMax, tFade
                    end
                end
            end
        end
    end
end

local defaultEntry = { front = makeDefaultAxle(), rear = makeDefaultAxle() }

local function getActiveEntry()
    local name = ac.getTyresName(0)
    if name ~= activeCompound then
        activeCompound = name
    end
    return (name and compoundCache[name]) or defaultEntry
end

-- ============================================================================
-- 2. Color Palettes (Exact acTyreRotate v1.0 Bright Green + Deep Thermal Look)
-- ============================================================================

-- Exact direct ndSlip color mapping (peripheral-vision tuned):
--   0.0 .. ndWhite     (0.0 .. 0.4) : Soft Off-White (low speed / straight)
--   ndWhite .. ndGreen (0.4 .. 0.8) : Bright Green (controlled grip inside limit)
--   ndGreen .. 1.0     (0.8 .. 1.0) : Bright Green -> Luminous Green-Yellow cusp right at 1.0 peak sweet spot
--   1.0 .. ndYellowMax (1.0 .. 1.1) : Vivid Bright Yellow (peak grip ceiling)
--   ndYellowMax .. ndRed (1.1 .. 2.5) : Vibrant Orange (controllable slide / understeer / oversteer)
--   >= ndRed           (2.5+)       : Full Blazing Red (lockup / spin / loss of control)
local function mapSlipColor(nd, alpha)
    local w = clamp(cfg.ndWhite, 0.15, 0.60)
    local g = math.max(clamp(cfg.ndGreen, 0.45, 0.95), w + 0.15)
    local y = math.max(cfg.ndYellowMax, 1.02)
    local r = math.max(cfg.ndRed, y + 0.40)
    local gEnter = math.min(g, w + 0.08)
    local peakCusp = math.min(1.00, y - 0.04)
    local oStart = lerp(y, r, 0.14)
    local oMid = lerp(y, r, 0.62)
    local stops = {
        { 0.00,     { 0.86, 0.89, 0.92 } }, -- Calm soft off-white (straight / low speed)
        { w * 0.88, { 0.88, 0.91, 0.92 } },
        { gEnter,   { 0.18, 0.88, 0.30 } }, -- Crisp entry into bright green at 0.4
        { g,        { 0.22, 0.95, 0.24 } }, -- 0.8 bright green ceiling
        { lerp(g, peakCusp, 0.50), { 0.56, 0.96, 0.16 } },
        { peakCusp, { 0.86, 0.96, 0.08 } }, -- Exact 1.00 green-yellow sweet-spot cusp
        { y,        { 0.98, 0.82, 0.05 } }, -- 1.10 vivid yellow top
        { oStart,   { 0.98, 0.48, 0.04 } }, -- Crisp orange entry right past 1.10
        { oMid,     { 0.94, 0.30, 0.04 } },
        { r,        { 0.92, 0.08, 0.08 } },
        { r + 0.4,  { 0.96, 0.04, 0.12 } },
    }
    return sampleColor(stops, nd, alpha)
end

-- Smooth bell intensity [0..1] peaking at ndSlip = 1.00 (active across 0.88 .. 1.14)
local function peakSweetSpotIntensity(nd)
    if not cfg.peakHint then return 0.0 end
    local dist = math.abs(nd - 1.00)
    if dist >= 0.14 then return 0.0 end
    local t = 1.0 - (dist / 0.14)
    return t * t * (3.0 - 2.0 * t)
end

local function mapTyreTempColor(tempC, ax, optFallback)
    local tMin = (ax and ax.optMin) or optFallback or 78.0
    local tMax = (ax and ax.optMax) or (tMin + 16.0)
    local fade = math.max(12.0, (ax and ax.optFade) or 22.0)
    local stops = {
        { tMin - fade * 1.35, { 0.05, 0.30, 0.76 } },
        { tMin - fade * 0.58, { 0.02, 0.54, 0.62 } },
        { tMin,               { 0.14, 0.84, 0.28 } },
        { tMax,               { 0.18, 0.88, 0.22 } },
        { tMax + fade * 0.48, { 0.78, 0.60, 0.04 } },
        { tMax + fade * 0.95, { 0.82, 0.32, 0.04 } },
        { tMax + fade * 1.45, { 0.76, 0.08, 0.08 } },
    }
    return sampleColor(stops, tempC, 0.98)
end

-- Wear bar color: Bright Green (fresh/High) -> Yellow (Mid) -> Orange (Low) -> Red (EOL)
local WEAR_STOPS = {
    { 0.00, { 0.90, 0.12, 0.10 } },
    { 0.25, { 0.92, 0.42, 0.06 } },
    { 0.55, { 0.92, 0.78, 0.08 } },
    { 0.80, { 0.20, 0.88, 0.28 } },
    { 1.00, { 0.16, 0.90, 0.30 } },
}

local function computeWheelWear(wheel, ax, simTime)
    if wheel.isBlown or wheel.tyreWear >= 0.999 then
        local flash = (math.floor(simTime * 3.0) % 2 == 0) and 1.0 or 0.22
        return 0.0, rgbm(0.95, 0.12, 0.12, flash), true, 0.0
    end

    local wm = ax and ax.wear
    if wm and wm.v94 > 0.1 then
        local vkm = math.max(0.0, (wheel.tyreVirtualKM or 0.0) * 10.0)
        local remFrac = clamp(1.0 - (vkm / wm.v94), 0.0, 1.0)
        local col
        if vkm > wm.v94 then
            local flash = (math.floor(simTime * 3.0) % 2 == 0) and 1.0 or 0.22
            col = rgbm(0.95, 0.12, 0.12, flash)
        elseif vkm > wm.v96 then
            local t = clamp((vkm - wm.v96) / math.max(0.01, wm.v94 - wm.v96), 0.0, 1.0)
            col = rgbm(lerp(0.92, 0.90, t), lerp(0.46, 0.12, t), lerp(0.06, 0.10, t), 0.98)
        elseif vkm > wm.v98 then
            local t = clamp((vkm - wm.v98) / math.max(0.01, wm.v96 - wm.v98), 0.0, 1.0)
            col = rgbm(lerp(0.92, 0.92, t), lerp(0.80, 0.46, t), lerp(0.08, 0.06, t), 0.98)
        elseif vkm > wm.v100 then
            local t = clamp((vkm - wm.v100) / math.max(0.01, wm.v98 - wm.v100), 0.0, 1.0)
            col = rgbm(lerp(0.18, 0.92, t), lerp(0.90, 0.80, t), lerp(0.28, 0.08, t), 0.98)
        else
            col = rgbm(0.16, 0.90, 0.30, 0.98)
        end
        return remFrac, col, (vkm >= wm.v94), math.max(0.0, wm.v94 - vkm)
    end

    -- Fallback for cars without WEAR_CURVE LUT
    local rawWear = math.max(0.0, wheel.tyreWear or 0.0)
    local remFrac = clamp(1.0 - rawWear, 0.0, 1.0)
    local col = sampleColor(WEAR_STOPS, remFrac, 0.98)
    if remFrac < 0.08 then
        col.mult = (math.floor(simTime * 3.0) % 2 == 0) and 1.0 or 0.25
    end
    return remFrac, col, (remFrac <= 0.01), nil
end

-- ============================================================================
-- 3. Elastic Spring-Damper Slip Tracker & Live Stint Lap Predictor
-- ============================================================================

local smoothSat = { 0, 0, 0, 0 }
local elasticSat = { 0, 0, 0, 0 }
local elasticVel = { 0, 0, 0, 0 }
local wheelLift = { false, false, false, false }

local stint = {
    prevMaxWear = 0.0,
    prevMaxVkm = 0.0,
    prevSpline = 0.0,
    stintDistLaps = 0.0,
    startVkm = { 0, 0, 0, 0 },
    startWear = { 0, 0, 0, 0 },
    initialized = false,
    lastSession = -1,
    predictedLaps = nil,  -- nil = unknown, -1 = no wear (0x), >= 0 = predicted remaining laps
}

local function resetStint(car)
    stint.stintDistLaps = 0.0
    stint.prevSpline = car.splinePosition or 0.0
    stint.prevMaxWear = 0.0
    stint.prevMaxVkm = 0.0
    for i = 0, 3 do
        local w = car.wheels[i]
        local tw = w.tyreWear or 0.0
        local vk = (w.tyreVirtualKM or 0.0) * 10.0
        stint.startWear[i + 1] = tw
        stint.startVkm[i + 1] = vk
        if tw > stint.prevMaxWear then stint.prevMaxWear = tw end
        if vk > stint.prevMaxVkm then stint.prevMaxVkm = vk end
    end
    stint.initialized = true
end

local function updatePhysics(dt)
    local car = ac.getCar(0)
    local sim = ac.getSim()
    if not car or not sim then return end

    dt = clamp(dt or 0.016, 0.0, 0.15)
    local entry = getActiveEntry()
    local spd = math.abs(car.speedKmh or 0.0)

    -- Sub-stepped spring-damper elastic oscillator (smooth organic rebound)
    local omega = 24.0
    local zeta = clamp(cfg.elasticDamping, 0.30, 1.00)
    local w2 = omega * omega
    local cDamp = 2.0 * zeta * omega
    local steps = math.max(1, math.ceil(dt / 0.008))
    local sdt = (dt > 0.0) and (dt / steps) or 0.0
    local maxCap = math.max(cfg.ndRed + 0.5, 3.0)

    for idx = 1, 4 do
        local w = car.wheels[idx - 1]
        local loadN = w.load or 0.0
        local nd = math.abs(w.ndSlip or 0.0)
        local rawSat = 0.0

        if loadN < 35.0 then
            rawSat = 0.0
            wheelLift[idx] = (spd > 15.0)
        elseif spd < 4.0 and nd < 1.20 then
            rawSat = 0.0
            wheelLift[idx] = false
        else
            wheelLift[idx] = false
            -- Direct AC engine ndSlip with gentle attenuation for nearly unloaded inside wheels
            local loadWeight = clamp((loadN - 35.0) / 415.0, 0.25, 1.0)
            rawSat = nd * loadWeight
        end

        -- Anti-spike attack/release EMA (45ms attack filters 1-frame ABS/curb spikes cleanly)
        local prev = smoothSat[idx]
        local tau = (rawSat >= prev) and 0.045 or 0.095
        local alpha = (dt > 0.0) and (1.0 - math.exp(-dt / tau)) or 1.0
        local filtered = prev + alpha * (rawSat - prev)
        smoothSat[idx] = filtered

        -- Elastic bar spring-damper integration driven by anti-spike filtered ndSlip
        local pos, vel = elasticSat[idx], elasticVel[idx]
        local target = math.min(filtered, maxCap)
        if sdt > 0.0 then
            for _ = 1, steps do
                local acc = w2 * (target - pos) - cDamp * vel
                vel = vel + acc * sdt
                pos = pos + vel * sdt
                if pos < 0.0 then pos, vel = 0.0, 0.0 end
            end
        else
            pos, vel = target, 0.0
        end
        elasticSat[idx], elasticVel[idx] = clamp(pos, 0.0, maxCap + 0.2), vel
    end

    -- Stint tracking & Remaining Laps Prediction (CMRT LUT + Live Driving Pace Blend)
    local curSession = sim.currentSessionIndex or 0
    if not stint.initialized or curSession ~= stint.lastSession then
        stint.lastSession = curSession
        resetStint(car)
    end

    local maxWear, maxVkm = 0.0, 0.0
    for i = 0, 3 do
        local tw = car.wheels[i].tyreWear or 0.0
        local vk = (car.wheels[i].tyreVirtualKM or 0.0) * 10.0
        if tw > maxWear then maxWear = tw end
        if vk > maxVkm then maxVkm = vk end
    end

    -- Detect tyre change in pits or session reset
    if maxWear < stint.prevMaxWear - 0.015 or maxVkm < stint.prevMaxVkm - 0.3 then
        resetStint(car)
    else
        stint.prevMaxWear = maxWear
        stint.prevMaxVkm = maxVkm
    end

    -- Accumulate continuous track progress in laps (ignoring pit-teleport jumps)
    local sp = car.splinePosition or 0.0
    local dsp = sp - stint.prevSpline
    if dsp < -0.5 then dsp = dsp + 1.0 end
    if dsp > 0.0 and dsp < 0.25 and not car.isInPit then
        stint.stintDistLaps = stint.stintDistLaps + dsp
    end
    stint.prevSpline = sp

    local rate = sim.tyreConsumptionRate or 1.0
    local trackKm = (sim.trackLengthM or 0.0) / 1000.0
    if rate <= 0.0001 then
        stint.predictedLaps = -1 -- Tyre wear disabled in session
        return
    end

    -- Compute minimum remaining laps across all 4 tyres (limiting tyre determines pit window)
    local worstLaps = nil
    local liveBlend = clamp((stint.stintDistLaps - 0.35) / 0.85, 0.0, 1.0)

    for idx = 1, 4 do
        local w = car.wheels[idx - 1]
        local ax = (idx <= 2) and entry.front or entry.rear
        local lapEst = nil

        if w.isBlown or (w.tyreWear or 0.0) >= 0.999 then
            lapEst = 0.0
        elseif ax.wear and ax.wear.v94 > 0.1 then
            local vkm = math.max(0.0, (w.tyreVirtualKM or 0.0) * 10.0)
            local remVkm = math.max(0.0, ax.wear.v94 - vkm)
            local theoLaps = (trackKm > 0.1) and ((remVkm / rate) / trackKm) or nil
            local liveLaps = nil
            if stint.stintDistLaps >= 0.35 then
                local dv = vkm - stint.startVkm[idx]
                if dv > 0.02 then
                    liveLaps = remVkm / (dv / stint.stintDistLaps)
                end
            end
            if theoLaps and liveLaps then
                lapEst = lerp(theoLaps, liveLaps, liveBlend)
            else
                lapEst = liveLaps or theoLaps
            end
        elseif stint.stintDistLaps >= 0.35 then
            local tw = w.tyreWear or 0.0
            local dw = tw - stint.startWear[idx]
            if dw > 0.0005 then
                lapEst = math.max(0.0, 1.0 - tw) / (dw / stint.stintDistLaps)
            end
        end

        if lapEst ~= nil then
            if worstLaps == nil or lapEst < worstLaps then
                worstLaps = lapEst
            end
        end
    end

    stint.predictedLaps = worstLaps
end

-- ============================================================================
-- 4. Vector + DirectWrite Renderer (Exact v1.0 Aesthetics + Outer Wear Bars)
-- ============================================================================

local COL_WHITE = rgbm(1.0, 1.0, 1.0, 1.0)
local COL_SHADOW = rgbm(0.02, 0.03, 0.05, 0.88)
local COL_PILL_BG = rgbm(0.08, 0.08, 0.08, 0.56)
local COL_PILL_RIM = rgbm(1.0, 1.0, 1.0, 0.65)
local COL_WEAR_BG = rgbm(0.06, 0.06, 0.08, 0.52)
local COL_WEAR_RIM = rgbm(1.0, 1.0, 1.0, 0.28)
local COL_RED_LIFT = rgbm(1.0, 0.16, 0.16, 0.96)
local COL_GLOSS_TYRE = rgbm(1.0, 1.0, 1.0, 0.06)
local COL_GLOSS_BAR = rgbm(1.0, 1.0, 1.0, 0.12)

local function drawCenteredShadowText(text, font, pxSize, cx, cy, col, shOff)
    ui.pushDWriteFont(font)
    local fs = dwriteSize(pxSize)
    local sz = ui.measureDWriteText(text, fs)
    local pos = vec2(cx - sz.x * 0.5, cy - sz.y * 0.5)
    ui.dwriteDrawText(text, fs, pos + vec2(shOff, shOff), COL_SHADOW)
    ui.dwriteDrawText(text, fs, pos, col)
    ui.popDWriteFont()
end

-- Piecewise bar height directly mapped to real ndSlip bands:
--   0.0 -> ndWhite       (0.0 .. 0.4) : 4.5 -> 10.5px (~32% height)
--   ndWhite -> ndGreen   (0.4 .. 0.8) : 10.5 -> 17.0px (~52% height)
--   ndGreen -> ndYellowMax (0.8 .. 1.1) : 17.0 -> 22.5px (~68% height; 1.0 peak right near ~20.7px)
--   ndYellowMax -> ndRed (1.1 .. 2.5) : 22.5 -> 33.0px (100% full height at >= 2.5!)
local function satToHalfH(nd, hhMin, hhWhite, hhGreen, hhYellow, hhMax)
    local w = clamp(cfg.ndWhite, 0.15, 0.60)
    local g = math.max(clamp(cfg.ndGreen, 0.45, 0.95), w + 0.15)
    local y = math.max(cfg.ndYellowMax, 1.02)
    local r = math.max(cfg.ndRed, y + 0.40)
    if nd <= w then
        return lerp(hhMin, hhWhite, clamp(nd / w, 0.0, 1.0))
    elseif nd <= g then
        return lerp(hhWhite, hhGreen, clamp((nd - w) / (g - w), 0.0, 1.0))
    elseif nd <= y then
        return lerp(hhGreen, hhYellow, clamp((nd - g) / (y - g), 0.0, 1.0))
    end
    return math.min(lerp(hhYellow, hhMax, clamp((nd - y) / (r - y), 0.0, 1.0)), hhMax)
end

local function drawScalePill(x, y, w, h, isPlus, s)
    local rad = 3.5 * s
    local p0, p1 = vec2(x, y), vec2(x + w, y + h)
    ui.drawRectFilled(p0, p1, COL_PILL_BG, rad)
    ui.drawRect(p0, p1, COL_PILL_RIM, rad, ui.CornerFlags.All, math.max(0.9, 1.0 * s))
    local cx, cy = x + w * 0.5, y + h * 0.5
    local arm, th = math.max(2.2, 3.4 * s), math.max(1.2, 1.4 * s)
    ui.drawRectFilled(vec2(cx - arm, cy - th * 0.5), vec2(cx + arm, cy + th * 0.5), COL_WHITE)
    if isPlus then
        ui.drawRectFilled(vec2(cx - th * 0.5, cy - arm), vec2(cx + th * 0.5, cy + arm), COL_WHITE)
    end
end

local function drawWearBar(x, y, w, h, remFrac, col, s)
    local rad = math.min(w * 0.5, 2.5 * s)
    local p0, p1 = vec2(x, y), vec2(x + w, y + h)
    ui.drawRectFilled(p0, p1, COL_WEAR_BG, rad)

    if remFrac > 0.005 then
        local fh = math.max(w * 0.7, h * remFrac)
        local fy = (y + h) - fh
        local fillRad = math.min(rad, fh * 0.5)
        ui.drawRectFilled(vec2(x, fy), p1, col, fillRad)
    end
    ui.drawRect(p0, p1, COL_WEAR_RIM, rad, ui.CornerFlags.All, math.max(0.8, 0.9 * s))
end

local function drawTyre(idx, tx, ty, th, isLeft, s, wheel, ax, simTime)
    local wOut, wMid, wIn, gap = 19.0 * s, 19.0 * s, 19.0 * s, 1.5 * s
    local rad = 7.5 * s
    local hhMin, hhWhite, hhGreen, hhYellow, hhMax = 4.5 * s, 10.5 * s, 17.0 * s, 22.5 * s, th * 0.5

    local coreTemp = wheel.tyreCoreTemperature or 65.0
    local psi = wheel.tyrePressure or 26.0
    local idealPsi = ax.idealPsi or 26.5
    local tempCol = mapTyreTempColor(coreTemp, ax, wheel.tyreOptimumTemperature)

    local shift = clamp(-(psi - idealPsi) * 2.2, -2.0, 4.5) * s
    local my = (idx <= 2) and (ty + shift) or ty
    local mh = math.max(12.0 * s, th - shift)

    local satCol = smoothSat[idx]
    local satEl = elasticSat[idx]
    local sc = mapSlipColor(satCol, 1.0)
    local peakGlow = wheelLift[idx] and 0.0 or peakSweetSpotIntensity(satCol)
    local over = satCol >= cfg.ndYellowMax
    local ba = over and 0.95 or ((satCol < cfg.ndWhite) and 0.45 or ((satCol < cfg.ndGreen) and 0.68 or 0.86))
    local bt = over and math.max(1.2, 1.55 * s) or math.max(1.0, 1.2 * s)
    local mix = over and 0.72 or 0.45
    local br, bg, bb = lerp(0.92, sc.r, mix), lerp(0.92, sc.g, mix), lerp(0.92, sc.b, mix)
    -- At 1.0 peak grip sweet spot, bloom the outermost contour to crisp luminous white!
    if peakGlow > 0.02 then
        br, bg, bb = lerp(br, 1.0, peakGlow), lerp(bg, 1.0, peakGlow), lerp(bb, 1.0, peakGlow)
        ba = lerp(ba, 1.0, peakGlow)
        bt = lerp(bt, math.max(1.8, 2.2 * s), peakGlow)
    end
    local borderCol = rgbm(br, bg, bb, ba)

    local xOut, xMid, xIn, tempBlockX, tempBlockW
    local outerCorners, innerCorners
    if isLeft then
        xOut = tx
        xMid = xOut + wOut + gap
        xIn = xMid + wMid + gap
        tempBlockX = xMid
        tempBlockW = (xIn + wIn) - xMid
        outerCorners = ui.CornerFlags.Left
        innerCorners = ui.CornerFlags.Right
    else
        xIn = tx
        xMid = xIn + wIn + gap
        xOut = xMid + wMid + gap
        tempBlockX = xIn
        tempBlockW = (xMid + wMid) - xIn
        outerCorners = ui.CornerFlags.Right
        innerCorners = ui.CornerFlags.Left
    end

    -- 1. Solid Thermal Strips (Middle + Inner)
    ui.drawRectFilled(vec2(xMid, my), vec2(xMid + wMid, my + mh), tempCol, 1.5 * s)
    ui.drawRectFilled(vec2(xIn, ty), vec2(xIn + wIn, ty + th), tempCol, rad, innerCorners)
    ui.drawRectFilled(vec2(xMid, my), vec2(xMid + wMid, my + mh * 0.22), COL_GLOSS_TYRE)
    ui.drawRectFilled(vec2(xIn, ty), vec2(xIn + wIn, ty + th * 0.22), COL_GLOSS_TYRE, rad, isLeft and ui.CornerFlags.TopRight or ui.CornerFlags.TopLeft)

    -- 2. Full-Width Center-Symmetric Elastic Slip Bar inside Transparent Outermost Strip
    local cy = ty + th * 0.5
    local inset = math.max(1.2, 1.6 * s)
    if wheelLift[idx] then
        local lh = 9.5 * s
        ui.drawRect(vec2(xOut + inset, cy - lh), vec2(xOut + wOut - inset, cy + lh), COL_RED_LIFT, math.min(rad, lh), outerCorners, math.max(1.4, 1.7 * s))
    else
        local hh = satToHalfH(satEl, hhMin, hhWhite, hhGreen, hhYellow, hhMax)
        local by, bh = cy - hh, hh * 2.0
        local fillA = (satCol < cfg.ndWhite) and lerp(0.58, 0.72, clamp(satCol / math.max(0.1, cfg.ndWhite), 0.0, 1.0))
                      or lerp(0.84, 0.96, clamp((satCol - cfg.ndWhite) / math.max(0.3, cfg.ndYellowMax - cfg.ndWhite), 0.0, 1.0))
        local barCol = mapSlipColor(satCol, fillA)
        local rc = math.min(rad, hh)
        ui.drawRectFilled(vec2(xOut, by), vec2(xOut + wOut, by + bh), barCol, rc, outerCorners)
        local glossH = math.min(bh * 0.22, 4.5 * s)
        local gx0 = xOut + (isLeft and (rc * 0.35) or 0.0)
        local gx1 = xOut + wOut - (isLeft and 0.0 or (rc * 0.35))
        ui.drawRectFilled(vec2(gx0, cy - glossH * 0.5), vec2(gx1, cy + glossH * 0.5), COL_GLOSS_BAR)
        -- Subtle centered white luminous core pill right at 1.0 peak grip sweet spot
        if peakGlow > 0.05 then
            local coreW = 8.0 * s
            local coreH = 3.2 * s
            local ocx = xOut + wOut * 0.5
            ui.drawRectFilled(
                vec2(ocx - coreW * 0.5, cy - coreH * 0.5),
                vec2(ocx + coreW * 0.5, cy + coreH * 0.5),
                rgbm(1.0, 1.0, 1.0, 0.92 * peakGlow),
                coreH * 0.5
            )
        end
    end

    -- 3. Crisp Rounded Outer Contour drawn ON TOP
    ui.drawRect(vec2(xOut, ty), vec2(xOut + wOut, ty + th), borderCol, rad, outerCorners, bt)

    -- 4. Core Temp Digits centered cleanly across Middle + Inner thermal block
    local tStr = string.format("%.0f°", clamp(coreTemp, 0.0, 999.0))
    local tPx = (#tStr >= 4) and (13.2 * s) or (15.5 * s)
    drawCenteredShadowText(tStr, FONT_BOLD, tPx, tempBlockX + tempBlockW * 0.5 + 0.5 * s, ty + th * 0.5, COL_WHITE, math.max(1.0, 1.2 * s))

    -- 5. Outer Vertical Thin Tyre Wear Bar (outside FL/RL left, outside FR/RR right)
    local wearW, wearGap = 5.0 * s, 4.5 * s
    local wearX = isLeft and (tx - wearGap - wearW) or (tx + 60.0 * s + wearGap)
    local remFrac, wearCol = computeWheelWear(wheel, ax, simTime)
    drawWearBar(wearX, ty, wearW, th, remFrac, wearCol, s)
end

-- ============================================================================
-- 5. CSP Entrypoints: Init, Background Update, Main Window & Settings Panel
-- ============================================================================

local isInitialized = false
local prevSessionTime = -1.0

local function onSessionReset()
    local car = ac.getCar(0)
    if car then resetStint(car) end
end

function script.update(dt)
    local sim = ac.getSim()
    if not isInitialized and sim then
        isInitialized = true
        loadCarTyreData()
        if not sim.isOnlineRace and ac.onSessionStart then
            ac.onSessionStart(onSessionReset)
        end
    end
    if sim and sim.isOnlineRace then
        local st = sim.currentSessionTime or 0.0
        if prevSessionTime > 1.0 and st < prevSessionTime - 1.0 then
            onSessionReset()
        end
        prevSessionTime = st
    end
    updatePhysics(dt)
end

function script.windowMain(dt)
    local car = ac.getCar(0)
    local sim = ac.getSim()
    if not car or not sim then return end

    local s = clamp(cfg.scale, 0.50, 2.50)
    local W, H = 176.0 * s, 238.0 * s
    local cx = W * 0.5
    local shOff = math.max(1.0, 1.15 * s)

    -- Reserve exact window size for AUTO_RESIZE
    ui.dummy(vec2(W, H))

    -- Optional subtle card background (0.0 = 100% transparent by default)
    if cfg.bgOpacity > 0.005 then
        ui.drawRectFilled(vec2(0, 0), vec2(W, H), rgbm(0.04, 0.05, 0.07, clamp(cfg.bgOpacity, 0.0, 1.0)), 10.0 * s)
    end

    local entry = getActiveEntry()
    local simTime = sim.time / 1000.0
    local fy, ry, th = 26.0 * s, 146.0 * s, 66.0 * s
    local lx, rx = 19.5 * s, 96.5 * s
    local lcx, rcx = lx + 30.0 * s, rx + 30.0 * s

    -- 1. Four Tyres + Symmetric Outer Slip Bars + Outer Vertical Wear Bars
    drawTyre(1, lx, fy, th, true,  s, car.wheels[0], entry.front, simTime)
    drawTyre(2, rx, fy, th, false, s, car.wheels[1], entry.front, simTime)
    drawTyre(3, lx, ry, th, true,  s, car.wheels[2], entry.rear,  simTime)
    drawTyre(4, rx, ry, th, false, s, car.wheels[3], entry.rear,  simTime)

    -- 2. Pure-White Soft Geometric PSI Readouts (never changes color)
    local psiPx = 14.5 * s
    drawCenteredShadowText(string.format("%.1f", car.wheels[0].tyrePressure or 0.0), FONT_SOFT, psiPx, lcx, 12.5 * s, COL_WHITE, shOff)
    drawCenteredShadowText(string.format("%.1f", car.wheels[1].tyrePressure or 0.0), FONT_SOFT, psiPx, rcx, 12.5 * s, COL_WHITE, shOff)
    drawCenteredShadowText(string.format("%.1f", car.wheels[2].tyrePressure or 0.0), FONT_SOFT, psiPx, lcx, 225.0 * s, COL_WHITE, shOff)
    drawCenteredShadowText(string.format("%.1f", car.wheels[3].tyrePressure or 0.0), FONT_SOFT, psiPx, rcx, 225.0 * s, COL_WHITE, shOff)

    -- 3. Center Remaining Laps Prediction (AC + CMRT Hybrid)
    local lapText, lapCol = "-- Laps", rgbm(0.86, 0.86, 0.86, 0.92)
    local pl = stint.predictedLaps
    if pl == -1 then
        lapText = "NO WEAR"
        lapCol = rgbm(0.82, 0.82, 0.82, 0.85)
    elseif pl ~= nil then
        if pl >= 99.5 then
            lapText = "99+ Laps"
            lapCol = COL_WHITE
        elseif pl >= 10.0 then
            lapText = string.format("%.0f Laps", pl)
            lapCol = COL_WHITE
        elseif pl >= 3.0 then
            lapText = string.format("%.1f Laps", pl)
            lapCol = COL_WHITE
        elseif pl >= 1.0 then
            lapText = string.format("%.1f Laps", pl)
            lapCol = rgbm(0.98, 0.82, 0.16, 1.0)
        else
            lapText = string.format("%.1f Laps", math.max(0.0, pl))
            lapCol = rgbm(1.0, 0.24, 0.22, 1.0)
        end
    end
    drawCenteredShadowText(lapText, FONT_SOFT, 12.8 * s, cx, 106.0 * s, lapCol, shOff)

    -- 4. Pure-White Live Scale Controls (-  1.0x  +)
    local pillY, pillW, pillH = 121.0 * s, 15.0 * s, 16.0 * s
    local downX, upX = cx - 30.0 * s, cx + 15.0 * s
    drawScalePill(downX, pillY, pillW, pillH, false, s)
    drawScalePill(upX, pillY, pillW, pillH, true, s)
    drawCenteredShadowText(string.format("%.1fx", s), FONT_SOFT, 10.8 * s, cx, pillY + pillH * 0.5, COL_WHITE, shOff)

    -- Click handling for - / + scaling
    if ui.mouseClicked(ui.MouseButton.Left) then
        local mp = ui.mouseLocalPos()
        if mp.y >= pillY and mp.y <= pillY + pillH then
            if mp.x >= downX and mp.x <= downX + pillW then
                cfg.scale = clamp(math.floor(cfg.scale * 10 + 0.5) / 10 - 0.10, 0.50, 2.50)
            elseif mp.x >= upX and mp.x <= upX + pillW then
                cfg.scale = clamp(math.floor(cfg.scale * 10 + 0.5) / 10 + 0.10, 0.50, 2.50)
            end
        end
    end
end

function script.windowSettings(dt)
    ui.text("acTyreRotate v1.2 Settings")
    ui.separator()
    local v
    v = ui.slider("##atr_scale", cfg.scale, 0.50, 2.50, "HUD Scale: %.2fx")
    cfg.scale = v
    v = ui.slider("##atr_bg", cfg.bgOpacity, 0.0, 1.0, "Background Opacity: %.2f")
    cfg.bgOpacity = v
    v = ui.slider("##atr_damp", cfg.elasticDamping, 0.30, 1.00, "Elastic Damping: %.2f")
    cfg.elasticDamping = v
    ui.separator()
    ui.text("Direct ndSlip Thresholds")
    cfg.ndWhite = ui.slider("##atr_nw", cfg.ndWhite, 0.15, 0.60, "Soft White Max (ndSlip): %.2f")
    cfg.ndGreen = ui.slider("##atr_ng", cfg.ndGreen, 0.45, 0.95, "Bright Green Max (ndSlip): %.2f")
    cfg.ndYellowMax = ui.slider("##atr_ny", cfg.ndYellowMax, 1.02, 1.80, "Yellow Peak Max (ndSlip): %.2f")
    cfg.ndRed = ui.slider("##atr_nr", cfg.ndRed, 1.50, 4.00, "Full Red (ndSlip): %.2f")
    if ui.checkbox("1.0 Peak Grip White Glow Hint", cfg.peakHint) then
        cfg.peakHint = not cfg.peakHint
    end
    if ui.button("Reset Defaults") then
        cfg.scale, cfg.bgOpacity, cfg.elasticDamping = 1.0, 0.0, 0.52
        cfg.ndWhite, cfg.ndGreen, cfg.ndYellowMax, cfg.ndRed, cfg.peakHint = 0.40, 0.80, 1.10, 2.50, true
    end
end

-- Export global entrypoints for full compatibility across all CSP versions
windowMain = script.windowMain
windowSettings = script.windowSettings
