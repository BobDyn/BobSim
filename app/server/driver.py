"""Resolve saved Study vehicles for the compiled Michigan driver."""

from app.server.studies import saved_vehicle
from bobsim.analyses.driver.compiled import main

if __name__ == "__main__":
    main(saved_vehicle)
