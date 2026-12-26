"""Resolve saved Study vehicles for the compiled Michigan driver."""

from app.studies import saved_vehicle
from simulations.lap.driver.compiled import main

if __name__ == "__main__":
    main(saved_vehicle)
