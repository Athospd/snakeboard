-- The five most fuel-efficient cars.
SELECT model, mpg, cyl, hp
FROM cars
ORDER BY mpg DESC
LIMIT 5
