from edifice.engine import changepoint, rating
from edifice.engine.error_bands import annual_band
from edifice.models import UtilityType


def test_bands_by_use_and_step():
    assert annual_band(UtilityType.ELECTRICITY, "Ofis") == 0.055
    assert annual_band(UtilityType.ELECTRICITY, "Sanayi") == 0.08
    assert annual_band(UtilityType.GAS, "Ofis") == 0.17
    assert annual_band(UtilityType.ELECTRICITY, "Ofis", has_step=True) > annual_band(UtilityType.ELECTRICITY, "Ofis")
    assert annual_band(UtilityType.WATER) is None


def test_bdg2_calibrated_constants():
    assert rating.LOG_SIGMA == 0.55
    # basamak eşiği enerji türüne göre ve gazda daha sıkı
    assert changepoint.F_MIN_BY_UTILITY["GAS"] > changepoint.F_MIN_BY_UTILITY["ELECTRICITY"] > changepoint.F_MIN
