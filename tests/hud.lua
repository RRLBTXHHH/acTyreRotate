local function frame(expected)
    labels, lift = {}, false
    script.update(0.016)
    windowMain(0.016)
    assert(labels[expected], "missing HUD label " .. expected)
end

assert(windowMain == script.windowMain and windowSettings == script.windowSettings)
frame("-- Laps")
assert(labels["26.5"] and labels["29.5"] and labels["82°"] and labels["85°"])
assert(windowSize.x == 176 and windowSize.y == 238)
car.wheels[2].load = 0
sim.tyreConsumptionRate = 0
frame("NO WEAR")
assert(lift)
car.wheels[2].load = 3000
sim.tyreConsumptionRate = 1
resetSession()
frame("-- Laps")
assert(not lift)

-- After 0.4 laps the fourth wheel has used 20%, the others only 10%.
for i = 0, 3 do car.wheels[i].tyreWear = i == 3 and 0.2 or 0.1 end
car.splinePosition = 0.2
frame("-- Laps")
car.splinePosition = 0.4
frame("1.6 Laps")
assert(labels["1.6 Laps"].g == 0.82)
car.wheels[0].isBlown = true
frame("0.0 Laps")
assert(labels["0.0 Laps"].g == 0.24)
car.wheels[0].isBlown = false
for i = 0, 3 do car.wheels[i].tyreWear = 0 end
frame("-- Laps")
sim.currentSessionIndex = 1
frame("-- Laps")

local function press(x, times)
    for i = 1, times do
        click = vec2(x * config.scale, 130 * config.scale)
        windowMain(0.016)
    end
    click = nil
end
press(110, 3)
frame("1.3x")
assert(math.abs(windowSize.x - 176 * 1.3) < 0.001)
press(110, 20)
assert(config.scale == 2.5)
press(65, 25)
assert(config.scale == 0.5)
toggle = true
windowSettings(0.016)
assert(labels["acTyreRotate v1.2 Settings"] and not config.peakHint)
toggle, reset = false, true
windowSettings(0.016)
assert(config.scale == 1 and config.peakHint and config.bgOpacity == 0)
