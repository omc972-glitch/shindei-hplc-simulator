"""Deterministik sanal simülasyon saati."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class SimulationClock:
    """Gerçek zamanı hız çarpanıyla sanal HPLC analiz zamanına dönüştüren deterministik saat."""

    elapsed_sec: float = 0.0
    speed_multiplier: float = 1.0
    paused: bool = False

    @property
    def elapsed_min(self) -> float:
        return self.elapsed_sec / 60.0

    def advance(self, real_dt_sec: float) -> float:
        """Gerçek zaman adımını çarpanla sanal saate ekler; sanal dt (sn) döner."""
        if real_dt_sec < 0:
            raise ValueError("real_dt_sec negatif olamaz.")
        if self.paused:
            return 0.0
        virtual_dt = real_dt_sec * self.speed_multiplier
        self.elapsed_sec += virtual_dt
        return virtual_dt

    def step_virtual(self, virtual_dt_sec: float) -> float:
        """Çarpanı baypas ederek doğrudan sanal zaman ilerletir (anlık/headless koşu için)."""
        if virtual_dt_sec < 0:
            raise ValueError("virtual_dt_sec negatif olamaz.")
        if self.paused:
            return 0.0
        self.elapsed_sec += virtual_dt_sec
        return virtual_dt_sec

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def reset(self) -> None:
        self.elapsed_sec = 0.0
        self.paused = False
