-- Minimal in-memory CSP model. Capture text and window size without a game session.
script = {}
local function noop() end
local vector = { __add = function(a, b) return vec2(a.x + b.x, a.y + b.y) end }
function vec2(x, y) return setmetatable({x = x, y = y}, vector) end
function rgbm(r, g, b, mult) return {r = r, g = g, b = b, mult = mult} end

sim = {time = 1000, trackLengthM = 5000, tyreConsumptionRate = 1, currentSessionIndex = 0}
car = {wheels = {}, speedKmh = 110, splinePosition = 0}
for i = 0, 3 do
    car.wheels[i] = {load = 3000, ndSlip = 1, tyreWear = 0, tyreVirtualKM = 0,
        tyrePressure = 26.5 + i, tyreCoreTemperature = 82 + i}
end

ac = {
    storage = function(defaults) config = defaults return config end,
    getCar = function(i) assert(i == 0) return car end,
    getSim = function() return sim end,
    getTyresName = function() return "S" end,
    onSessionStart = function(callback) resetSession = callback end,
    INIConfig = {carData = function() return tyreData end},
}
labels = {}
ui = {
    DWriteFont = function(name) return name end,
    CornerFlags = {All = 1, Left = 2, Right = 3, TopRight = 4, TopLeft = 5},
    MouseButton = {Left = 0},
    dummy = function(size) windowSize = size end,
    drawRect = function(_, _, color)
        if color.r == 1 and color.g == 0.16 then lift = true end
    end,
    drawRectFilled = noop, pushDWriteFont = noop, popDWriteFont = noop,
    measureDWriteText = function() return vec2(14, 10) end,
    dwriteDrawText = function(text, _, _, color) labels[text] = color end,
    mouseClicked = function() return click ~= nil end,
    mouseLocalPos = function() return click end,
    text = function(text) labels[text] = true end, separator = noop,
    slider = function(_, value) return value end,
    checkbox = function() return toggle end,
    button = function() return reset end,
}
