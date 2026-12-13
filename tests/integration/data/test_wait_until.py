"""`wait_until` ne décompte pas le temps passé en veille par le poste (constaté : un test de panne échoué après 10 h de veille, alors que rien n'avait avancé dans la pile gelée)
et reste strict dans tous les autres cas. Test pur : le temps est simulé, aucun service n'est appelé."""
import pytest

import conftest as data


class Clock:
    """Horloge simulée : `sleep` fait avancer le temps de la durée demandée plus, une fois, une veille du poste."""
    def __init__(self, suspend_at: float | None = None, suspension: float = 0):
        self.now, self.suspend_at, self.suspension = 1000.0, suspend_at, suspension

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        if self.suspend_at is not None and self.now >= self.suspend_at:
            self.now += self.suspension
            self.suspend_at = None


@pytest.fixture()
def clock(monkeypatch):
    def install(**kw):
        c = Clock(**kw)
        monkeypatch.setattr(data, "time", c)                                  # seul le module de `wait_until` voit l'horloge simulée
        return c
    return install


def test_a_condition_that_never_comes_true_times_out_at_the_given_delay(clock):
    c = clock()
    with pytest.raises(AssertionError, match=r"délai dépassé \(60 s\) : jamais"):
        data.wait_until(lambda: False, timeout=60, interval=5, what="jamais")
    assert 60 <= c.now - 1000.0 < 70, "le délai n'est ni raccourci ni prolongé sans veille"


def test_a_suspension_of_the_host_is_not_counted_against_the_delay(clock, capsys):
    c = clock(suspend_at=1020.0, suspension=36000)                          # 10 h de veille au vingtième seconde
    state = {"ready_at": 1000.0 + 20 + 36000 + 30}                          # la condition n'est vraie que 30 s (de temps de pile) après le réveil
    assert data.wait_until(lambda: c.now >= state["ready_at"], timeout=60, interval=5, what="alerte après réveil") is True
    assert "veille du poste détectée" in capsys.readouterr().out


def test_a_suspension_does_not_hide_a_condition_that_is_still_false_after_the_full_delay(clock):
    c = clock(suspend_at=1020.0, suspension=36000)
    with pytest.raises(AssertionError, match=r"hors veille du poste 36000 s"):
        data.wait_until(lambda: False, timeout=60, interval=5, what="toujours fausse")
    assert c.now - 1000.0 - 36000 >= 60, "au moins le délai demandé s'est écoulé hors veille"


def test_a_slow_check_is_not_taken_for_a_suspension(clock, capsys):
    c = clock()
    calls = []

    def slow_check():
        c.now += 25                                                          # un appel lent (25 s) n'est pas une veille
        calls.append(c.now)
        return len(calls) >= 3

    assert data.wait_until(slow_check, timeout=120, interval=2, what="lent") is True
    assert "veille" not in capsys.readouterr().out


def test_the_credit_for_suspensions_is_capped_so_the_wait_can_never_be_endless(clock):
    c = clock(suspend_at=1020.0, suspension=data.MAX_SUSPENSION_CREDIT * 3)         # une « veille » trois fois plus longue que le plafond
    with pytest.raises(AssertionError, match=r"hors veille du poste 50400 s"):
        data.wait_until(lambda: False, timeout=60, interval=5, what="plafond")
    assert c.now - 1000.0 - data.MAX_SUSPENSION_CREDIT * 3 < 100, "la veille n'est pas créditée au-delà du plafond ; seul le délai demandé s'écoule ensuite"


def test_a_blocked_service_while_the_host_is_awake_gets_no_credit_at_all(clock, capsys):
    c = clock()
    with pytest.raises(AssertionError, match=r"délai dépassé \(60 s\) : bloqué"):
        data.wait_until(lambda: False, timeout=60, interval=5, what="bloqué")
    assert "veille" not in capsys.readouterr().out and c.now - 1000.0 < 70

