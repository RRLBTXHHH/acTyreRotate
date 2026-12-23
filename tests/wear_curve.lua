-- Synthetic curve with the 94% point at 10 virtual km (100 after scaling).
local axle = {SHORT_NAME = {"S"}, WEAR_CURVE = {"wear.lut"}}
tyreData = {sections = {FRONT = axle, REAR = axle}}
ac.DataLUT11 = setmetatable({
    carData = function(_, file)
        assert(file == "wear.lut")
        return {
            getPointInput = function(_, i) return ({0, 4, 7, 10})[i + 1] or 0/0 end,
            getPointOutput = function(_, i) return 100 - 2 * i end,
        }
    end,
}, {
    __call = function()
        return {
            add = function(self, x, y) self[x] = y end,
            get = function(self, x) return self[x] end,
        }
    end,
})

local function expect(text)
    labels = {}
    script.update(0.016)
    script.windowMain(0.016)
    assert(labels[text], "expected " .. text)
end

expect("20 Laps")  -- 100 km / 5 km
sim.tyreConsumptionRate = 2
expect("10 Laps")
sim.tyreConsumptionRate = 1
for i = 1, 7 do
    car.splinePosition = (i * 0.2) % 1
    car.wheels[0].tyreVirtualKM = i * 0.2
    script.update(0.016)
end
expect("8.6 Laps")  -- 86 km left at an observed rate of 10 km/lap
car.wheels[0].tyreVirtualKM = 0
expect("20 Laps")
